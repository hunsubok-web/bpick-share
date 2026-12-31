/**
 * BPICK-PLATFORM-LEGAL-20261231 — Apps Script CONSENT_EVENTS 동의 이력 원장 운영 코드 (V1.2, 2026-12-31 cutover)
 * ============================================================================================
 * ■ 상태: 운영 배포(PROD) — 운영 Apps Script 프로젝트 `[PROD] BPICK CONSENT_EVENTS 운영`에 배포됨.
 *   운영 시트 `[PROD] BPICK CONSENT_EVENTS`(CONSENT_EVENTS 탭, 32열, 소유자 단독)만 사용한다.
 * ■ 운영 ScriptProperties: CONSENT_EVENTS_SHEET_ID(운영 시트 ID), CONSENT_EVENTS_TOKEN(운영 전용 토큰),
 *   CONSENT_DOCUMENTS_JSON(레지스트리 documentIndex). CONSENT_EVENTS_TEST_MODE 는 미설정(또는 'false').
 *   시트 "CONSENT_EVENTS" 헤더 1행 = 아래 CE_COLUMNS 32열.
 *   ※ 토큰/시크릿은 ScriptProperties 에만 보관한다. 공개 HTML·클라이언트 JS·본 코드에 하드코딩 금지.
 * ■ 설계 요약 (V1.2 rev2 P0 1~4 + V1.2 rev3 2차 검수 1·2·3·4):
 *   - 시트에는 appendRow 만 한다(수정·삭제 함수 없음) + prevHash/recordHash 해시 체인.
 *     (예외: 실패한 트랜잭션에서만 append 된 행을 되돌리는 ceRollbackRows_ 의 deleteRows — 커밋된 원장은 불변)
 *   - serverTimestamp 는 서버 시각(new Date())으로만 기록한다. 클라이언트가 보낸 body.now /
 *     clientTimestamp / serverTimestamp 등은 기록 시각·만료·조용시간 판정에 절대 사용하지 않는다.
 *     테스트 시각 주입은 격리 테스트 환경 플래그(ScriptProperties.CONSENT_EVENTS_TEST_MODE=true)와
 *     ceTestSetNowForIsolatedTest_() 가 모두 있을 때만 허용된다.
 *   - 중복 접수(idempotencyKey) 검사 → 검증 → 저장(appendRow + read-back) 전체를 같은
 *     LockService.getScriptLock().waitLock(30000) 잠금 범위 안에서 수행한다.
 *   - 배치 중 일부 저장 실패 시 이번 트랜잭션에서 쓴 행을 되돌리고(롤백) {ok:false, code:'STORAGE_WRITE_FAILED',
 *     status:'FAILED_ROLLED_BACK', idempotencyState:'ROLLED_BACK', retryable:true} 로 fail-closed.
 *     같은 idempotencyKey 로 재시도 가능(중복 접수로 막지 않음).
 *   - 광고·교차공유 판정은 클라이언트 동의 플래그를 신뢰하지 않고 ceLedgerLatestConsent_ 로
 *     실제 CONSENT_EVENTS 원장의 최신 동의·철회·만료 상태를 조회해 판정한다.
 *   - intakeId 는 서버가 발급(IN-YYYYMMDD-XXXXXX), 동의 문서 버전·원문 해시(FNV-1a, UTF-16)를 서버 레지스트리와 대조.
 *   - 철회는 WITHDRAWN 이벤트를 append(priorEventId 연결).
 *   - 교차마케팅 조합 6방향: RENTAL>TELECOM · TELECOM>RENTAL · TELECOM>MOBILE · MOBILE>TELECOM ·
 *     RENTAL>MOBILE · MOBILE>RENTAL (전 조합 approved:false 기본 차단, 휴대폰 상품은 공개·접수·영업 차단).
 *   - 보유기간: 상담 종료 후 90일 / 무응답 30일 종결 / 마케팅 최대 2년 / 철회 즉시 파기·14일 통지.
 *   - V1.2 final 최종 보완 3건: ① 원장 스코프(상품 scopeProducts·채널 scopeChannels·사업자) 정본 검증
 *     (PRODUCT/CHANNEL/BUSINESS_SCOPE_MISMATCH, CE_COLUMNS 32열) ② 통합 광고 발송 2년 만료(CONSENT_EXPIRED)
 *     ③ 저장 실패 + 롤백 실패 시 idempotencyKey MANUAL_REVIEW_LOCKED 영속 잠금(재시도·후속 판정 즉시 차단, retryable=false).
 *   - V1.2 RC 최종 교차검증 보완 1: ① idempotencyKey 미전달 요청에서도 잠금 저장소 손상 검사(손상 시 fail-closed)
 *     ② 원장 최신 상태의 idempotencyKey(관련 키 포함) 잠금 확인 ③ 잠금 인덱스(idempotencyKey·requestId·customerId·
 *     subjectRef·intakeId)로 오염 접수·고객의 다른 요청 키 우회 차단 ④ MANUAL_REVIEW_LOCKED 시 광고·교차·재시도 전면 금지.
 *   - V1.2 RC T-04: ceWithLock_ 의 LOCK_TIMEOUT 원인 수정 — Apps Script Lock.waitLock(timeout) 은 성공 시
 *     undefined 를 반환하고 타임아웃 시에만 예외를 던지므로 try/catch + hasLock() 재확인으로 판정하고
 *     finally 에서 SpreadsheetApp.flush() 후 releaseLock() 한다.
 * ============================================================================================
 */

var CE_COLLECTION = 'CONSENT_EVENTS';
var CE_COLUMNS = [
  'ledgerSeq', 'eventId', 'intakeId', 'subjectRef', 'businessId', 'recipientId', 'pageId',
  'purposeCode', 'legalBasisCode', 'documentType', 'documentVersion', 'displayedTextHash',
  'documentTextSha256', 'decision', 'channel', 'method', 'evidenceRef', 'actorRole', 'priorEventId',
  'retentionClass', 'approvalStatus', 'idempotencyKey', 'intakePayloadHash', 'scopeProducts', 'scopeChannels',
  'clientTimestampUtc', 'clientTimestampKst', 'serverTimestampUtc', 'serverTimestampKst', 'recordedAt',
  'prevHash', 'recordHash'
];
var CE_GENESIS = 'GENESIS';
var CE_KST_OFFSET_MS = 9 * 3600 * 1000;
/* 격리 테스트 전용 상태 — 운영 경로에서는 절대 사용되지 않는다. */
var CE_TEST_NOW_OVERRIDE_ = null;
var CE_TEST_FAIL_WRITE_AT_ = null;
var CE_TEST_FAIL_ROLLBACK_ = false;
var CE_MANUAL_REVIEW_STORE_KEY_ = 'CONSENT_MANUAL_REVIEW_LOCKED_KEYS';
var CE_MANUAL_REVIEW_WARNING_ = '관리자 수동 점검 필요: 원장 저장 실패 후 롤백까지 실패하여 해당 idempotencyKey 가 MANUAL_REVIEW_LOCKED 상태로 잠겼습니다. 자동 재시도·후속 광고/교차공유 판정은 차단됩니다.';
var CE_RULES = {
  consentVersion: 'V1.2',
  approvalStatus: 'APPROVED',
  metaApprovalStatus: 'APPROVED',
  retention: { consultationDays: 90, noResponseCloseDays: 30, marketingMaxYears: 2, reconfirmYears: 2, withdrawalNoticeDays: 14 },
  quietHours: { startHour: 21, endHour: 8 },
  marketing: {
    adSendEnabled: false, crossShareEnabled: false, crossProductEnabled: false,
    approvedCombinations: [], marketingMaxYears: 2,
    channels: {
      SMS: { enabled: false, freeOptOut: null, senderApproved: false },
      KAKAO: { enabled: false, freeOptOut: null, senderApproved: false }
    }
  },
  services: {
    COWAY_RENTAL: { businessId: 'RENTAL', public: true, intake: true, marketing: true },
    TELECOM_INTERNET: { businessId: 'TELECOM', public: true, intake: true, marketing: true },
    MOBILE: { businessId: 'TELECOM', public: false, intake: false, marketing: false },
    GROUP_BUY: { businessId: null, public: false, intake: false, marketing: false }
  },
  combinations: [
    { id: 'RENTAL>TELECOM', transferType: 'THIRD_PARTY_PROVISION', fromBusinessId: 'RENTAL', toBusinessId: 'TELECOM', fromProduct: 'COWAY_RENTAL', toProduct: 'TELECOM_INTERNET', approved: false },
    { id: 'TELECOM>RENTAL', transferType: 'THIRD_PARTY_PROVISION', fromBusinessId: 'TELECOM', toBusinessId: 'RENTAL', fromProduct: 'TELECOM_INTERNET', toProduct: 'COWAY_RENTAL', approved: false },
    { id: 'TELECOM>MOBILE', transferType: 'SAME_BUSINESS_CROSS_PRODUCT', fromBusinessId: 'TELECOM', toBusinessId: 'TELECOM', fromProduct: 'TELECOM_INTERNET', toProduct: 'MOBILE', approved: false },
    { id: 'MOBILE>TELECOM', transferType: 'SAME_BUSINESS_CROSS_PRODUCT', fromBusinessId: 'TELECOM', toBusinessId: 'TELECOM', fromProduct: 'MOBILE', toProduct: 'TELECOM_INTERNET', approved: false },
    { id: 'RENTAL>MOBILE', transferType: 'THIRD_PARTY_PROVISION', fromBusinessId: 'RENTAL', toBusinessId: 'TELECOM', fromProduct: 'COWAY_RENTAL', toProduct: 'MOBILE', approved: false },
    { id: 'MOBILE>RENTAL', transferType: 'THIRD_PARTY_PROVISION', fromBusinessId: 'TELECOM', toBusinessId: 'RENTAL', fromProduct: 'MOBILE', toProduct: 'COWAY_RENTAL', approved: false }
  ]
  /* 레지스트리(동의 문서 원문 해시·사업자·페이지)는 시트 ScriptProperties.CONSENT_DOCUMENTS_JSON 에서 읽는다. */
};
var CE_CONFIG_BLOCK_CODES_ = ['ADS_DISABLED', 'PRODUCT_NOT_ALLOWED', 'BUSINESS_PRODUCT_MISMATCH', 'SENDER_MISMATCH',
  'CHANNEL_DISABLED', 'FREE_OPT_OUT_NOT_READY', 'SENDER_NOT_APPROVED', 'SUBCONTRACTED_DATA',
  'EXISTING_CUSTOMER_UNVERIFIED', 'UNKNOWN_COMBINATION', 'TARGET_PRODUCT_BLOCKED', 'INVALID_COMBINATION',
  'SOURCE_PRODUCT_BLOCKED', 'CROSS_SHARE_DISABLED', 'CROSS_PRODUCT_DISABLED', 'COMBINATION_NOT_APPROVED',
  'VERSION_NOT_APPROVED'];
/* 동의 상태·철회·만료·증빙 코드(설정 차단 다음 우선순위) — 최종 보완 1 */
var CE_CONSENT_STATE_CODES_ = ['NO_CONSENT', 'WITHDRAWN', 'NO_CROSS_SHARE_CONSENT', 'MARKETING_CONSENT_MISSING',
  'MARKETING_WITHDRAWN', 'AD_RECEIPT_CONSENT_MISSING', 'AD_RECEIPT_WITHDRAWN', 'NO_GRANT_TIME', 'INVALID_TIME',
  'CONSENT_EXPIRED', 'RECONFIRM_DUE', 'QUIET_HOURS', 'REQUIRED_CONSENT_EVIDENCE_MISSING', 'INTAKE_ID_MISSING',
  'EVIDENCE_REF_MISSING', 'CONSENT_TEXT_HASH_MISSING', 'CONSENT_VERSION_MISSING', 'STALE_VERSION',
  'CROSS_SHARE_CONSENT_REQUIRED'];
var CE_PRODUCT_SCOPE_CODES_ = ['PRODUCT_CONSENT_LIST_MISSING', 'PRODUCT_NOT_CONSENTED'];
var CE_CHANNEL_SCOPE_CODES_ = ['CHANNEL_CONSENT_LIST_MISSING', 'CHANNEL_NOT_CONSENTED'];

/* ------------------------------ 유틸 ------------------------------ */
function ceProps_() { return PropertiesService.getScriptProperties(); }
function ceSheet_() {
  var id = ceProps_().getProperty('CONSENT_EVENTS_SHEET_ID');
  if (!id) throw ceErr_('NOT_CONFIGURED_TEST_ONLY', 'CONSENT_EVENTS_SHEET_ID 미설정(테스트 전용 후보 코드)', 503);
  var ss = SpreadsheetApp.openById(id);
  var sh = ss.getSheetByName(CE_COLLECTION);
  if (!sh) throw ceErr_('SHEET_NOT_FOUND', 'CONSENT_EVENTS 시트가 없습니다(자동 생성하지 않음)', 503);
  return sh;
}
function ceDocs_() {
  var raw = ceProps_().getProperty('CONSENT_DOCUMENTS_JSON');
  if (!raw) throw ceErr_('NOT_CONFIGURED_TEST_ONLY', 'CONSENT_DOCUMENTS_JSON 미설정', 503);
  return JSON.parse(raw);
}
function ceErr_(code, message, status) { var e = new Error(message); e.code = code; e.status = status || 422; return e; }
function ceGate_(code, reason) { return { allowed: false, code: code, reason: reason }; }
function ceScopeJson_(v) { return (v instanceof Array) ? JSON.stringify(v) : ''; }
function ceScopeList_(v) {
  if (v instanceof Array) return v.slice();
  if (typeof v === 'string' && v) { try { var a = JSON.parse(v); return (a instanceof Array) ? a : null; } catch (e) { return null; } }
  return null;
}
function ceLedgerBusinessScopeOk_(request, states) {
  // 요청 businessId/senderBusinessId 가 원장 동의 사업자 범위(정본)와 일치하는지 검증한다.
  var rq = request || {};
  var rb = rq.businessId, rs = rq.senderBusinessId;
  var ids = []; (states || []).forEach(function (s) { if (s) ids.push(s.businessId); });
  if (!rb || !ids.length) return false;
  for (var i = 0; i < ids.length; i++) {
    if (!ids[i] || rb !== ids[i]) return false;
    if (rs !== undefined && rs !== null && rs !== '' && rs !== ids[i]) return false;
  }
  return true;
}
function ceScopeGateResult_(res, request, states, checkChannel) {
  // 원장 기반 게이트 결과에 원장 동의 범위(사업자·상품·채널) 검증을 적용한다(최종 보완 1).
  var code = res.code;
  if (res.allowed !== true && CE_CONSENT_STATE_CODES_.indexOf(code) >= 0) return null;
  if (!ceLedgerBusinessScopeOk_(request, states)) return ceGate_('BUSINESS_SCOPE_MISMATCH', '요청 사업자가 원장 동의 사업자 범위와 불일치(또는 원장 사업자 범위 없음)');
  if (res.allowed === true || CE_CONFIG_BLOCK_CODES_.indexOf(code) >= 0) return null;
  if (CE_PRODUCT_SCOPE_CODES_.indexOf(code) >= 0) return ceGate_('PRODUCT_SCOPE_MISMATCH', '요청 상품이 원장 동의 상품 범위를 벗어났거나 원장에 상품 범위가 없음');
  if (checkChannel !== false && CE_CHANNEL_SCOPE_CODES_.indexOf(code) >= 0) return ceGate_('CHANNEL_SCOPE_MISMATCH', '요청 채널이 원장 동의 채널 범위를 벗어났거나 원장에 채널 범위가 없음');
  return null;
}
function ceCrossScopeGate_(res, request, state, comboId) {
  // 교차마케팅 원장 게이트에 사업자(송신·수령)·상품 범위 검증을 적용한다.
  var code = res.code;
  if (res.allowed !== true && (CE_CONFIG_BLOCK_CODES_.indexOf(code) >= 0 || CE_CONSENT_STATE_CODES_.indexOf(code) >= 0)) return null;
  if (!state.businessId || request.businessId !== state.businessId) return ceGate_('BUSINESS_SCOPE_MISMATCH', '요청 사업자가 원장 교차마케팅 동의 사업자 범위와 불일치(또는 원장 사업자 범위 없음)');
  var combo = ceFindCombo_(comboId);
  var sr = state.recipientId || '', rr = request.recipientId;
  if (combo && combo.transferType === 'THIRD_PARTY_PROVISION') {
    if (!sr || sr !== combo.toBusinessId || rr !== sr) return ceGate_('BUSINESS_SCOPE_MISMATCH', '수령 사업자가 원장 동의 범위(수령 사업자)와 불일치');
  } else if (sr && rr !== undefined && rr !== null && rr !== '' && rr !== sr) {
    return ceGate_('BUSINESS_SCOPE_MISMATCH', '수령 사업자가 원장 동의 범위(수령 사업자)와 불일치');
  }
  if (state.products instanceof Array) {
    if (!state.products.length) return ceGate_('PRODUCT_SCOPE_MISMATCH', '원장에 교차마케팅 동의 상품 범위가 없음');
    if (request.product && state.products.indexOf(request.product) < 0) return ceGate_('PRODUCT_SCOPE_MISMATCH', '요청 상품이 원장 동의 상품 범위를 벗어남');
  }
  return null;
}
/* ---------- MANUAL_REVIEW_LOCKED (저장 실패 + 롤백 실패 시 fail-closed 영속 잠금) ---------- */
function ceManualReviewLocks_() {
  try {
    var raw = ceProps_().getProperty(CE_MANUAL_REVIEW_STORE_KEY_);
    var m = raw ? JSON.parse(raw) : {};
    return (m && typeof m === 'object' && !(m instanceof Array)) ? m : { '__CORRUPTED__': { status: 'MANUAL_REVIEW_LOCKED', reason: 'LOCK_STORE_CORRUPTED' } };
  } catch (e) {
    return { '__CORRUPTED__': { status: 'MANUAL_REVIEW_LOCKED', reason: 'LOCK_STORE_CORRUPTED' } };
  }
}
function ceLockStoreCorrupted_() {
  var m = ceManualReviewLocks_();
  return !!m['__CORRUPTED__'];
}
function ceIsManualReviewLocked_(key) {
  var m = ceManualReviewLocks_();
  return !!m['__CORRUPTED__'] || (!!key && !!m[key]);
}
function ceFindManualReviewLock_(fields) {
  // 잠금 저장소 손상·idempotencyKey·requestId·customerId·subjectRef·intakeId 인덱스에서 잠금 항목을 찾는다.
  var m = ceManualReviewLocks_();
  if (m['__CORRUPTED__']) return { entry: m['__CORRUPTED__'], matchedBy: 'LOCK_STORE_CORRUPTED' };
  var f = fields || {};
  if (f.idempotencyKey && m[f.idempotencyKey]) return { entry: m[f.idempotencyKey], matchedBy: 'idempotencyKey' };
  var idx = {};
  ['requestId', 'customerId', 'subjectRef', 'intakeId'].forEach(function (k) { if (f[k]) idx[k] = String(f[k]); });
  var keys = Object.keys(idx);
  if (!keys.length) return null;
  var names = Object.keys(m);
  for (var i = 0; i < names.length; i++) {
    var e = m[names[i]];
    if (!e || typeof e !== 'object') continue;
    for (var j = 0; j < keys.length; j++) {
      var k = keys[j];
      if (e[k] && String(e[k]) === idx[k]) return { entry: e, matchedBy: k };
    }
  }
  return null;
}
function ceLockManualReview_(key, reason, index) {
  var m = ceManualReviewLocks_();
  var idx = index || {};
  var entry = { idempotencyKey: key, requestId: idx.requestId || null, customerId: idx.customerId || null,
    subjectRef: idx.subjectRef || null, intakeId: idx.intakeId || null,
    status: 'MANUAL_REVIEW_LOCKED', retryable: false, manualReviewRequired: true,
    adminAlert: true, reason: reason || '', lockedAt: ceKstIso_(ceServerNow_()),
    warning: CE_MANUAL_REVIEW_WARNING_, contaminatedRecords: idx.contaminatedRecords || 0 };
  m[key] = entry;
  try { ceProps_().setProperty(CE_MANUAL_REVIEW_STORE_KEY_, JSON.stringify(m)); }
  catch (e) { /* 저장 실패 시에도 메모리 내 잠금은 유지하고 이후 조회에서 fail-closed 로 동작 */ }
  return entry;
}
function ceManualReviewGate_(key, opts) {
  var o = opts || {};
  var g = { allowed: false, code: 'MANUAL_REVIEW_LOCKED',
    reason: o.corrupted ? '잠금 저장소가 손상되어 fail-closed 차단 중입니다(MANUAL_REVIEW_LOCKED) — 관리자 수동 점검 전까지 모든 접수·재시도·후속 판정 차단'
      : '원장 저장 실패·롤백 실패로 잠긴 접수·고객(MANUAL_REVIEW_LOCKED) — 관리자 수동 점검 전까지 자동 재시도·후속 판정 차단',
    source: 'SERVER_LEDGER', manualReviewRequired: true, retryable: false, warning: CE_MANUAL_REVIEW_WARNING_,
    adminAlert: true, idempotencyKey: key };
  if (o.corrupted) g.lockStoreCorrupted = true;
  if (o.matchedBy) g.matchedBy = o.matchedBy;
  if (o.entry && typeof o.entry === 'object') {
    if (o.entry.idempotencyKey) g.lockedIdempotencyKey = o.entry.idempotencyKey;
    if (o.entry.lockedAt) g.lockedAt = o.entry.lockedAt;
    if (o.entry.reason) g.lockReason = o.entry.reason;
  }
  return g;
}
function ceLedgerLockGate_(request, states) {
  // idempotencyKey 미전달 요청에서도 잠금 저장소 손상·잠금 인덱스(requestId·customerId·subjectRef·intakeId)·
  // 원장 최신 상태의 idempotencyKey 잠금을 확인해 다른 요청 키 우회를 차단한다.
  var r = request || {};
  var direct = ceFindManualReviewLock_(r);
  if (direct) return ceManualReviewGate_(r.idempotencyKey || (direct.entry && direct.entry.idempotencyKey) || null,
    { matchedBy: direct.matchedBy, entry: direct.entry, corrupted: direct.matchedBy === 'LOCK_STORE_CORRUPTED' });
  for (var i = 0; i < (states || []).length; i++) {
    var s = states[i]; if (!s) continue;
    var hit = ceFindManualReviewLock_({ idempotencyKey: s.idempotencyKey, requestId: s.requestId, subjectRef: s.subjectRef, intakeId: s.intakeId });
    if (hit) return ceManualReviewGate_((hit.entry && hit.entry.idempotencyKey) || s.idempotencyKey || null,
      { matchedBy: 'ledger:' + hit.matchedBy, entry: hit.entry, corrupted: hit.matchedBy === 'LOCK_STORE_CORRUPTED' });
    var rel = s.relatedIdempotencyKeys || [];
    for (var j = 0; j < rel.length; j++) {
      var hk = ceFindManualReviewLock_({ idempotencyKey: rel[j] });
      if (hk) return ceManualReviewGate_(rel[j], { matchedBy: 'ledger:' + hk.matchedBy, entry: hk.entry, corrupted: hk.matchedBy === 'LOCK_STORE_CORRUPTED' });
    }
  }
  return null;
}
function ceLedgerLockError_(idem, opts) {
  var o = opts || {};
  var e = ceErr_('MANUAL_REVIEW_LOCKED', o.corrupted ? '잠금 저장소가 손상되어 fail-closed 차단 중입니다. 관리자 수동 점검 전까지 자동 재시도·후속 처리가 차단됩니다.'
    : '원장 저장 실패·롤백 실패로 잠긴 idempotencyKey 입니다. 관리자 수동 점검 전까지 자동 재시도·후속 처리가 차단됩니다.', 503);
  e.idempotencyState = 'MANUAL_REVIEW_LOCKED'; e.retryable = false; e.manualReviewRequired = true;
  e.adminAlert = true; e.locked = true; e.warning = CE_MANUAL_REVIEW_WARNING_;
  e.statusOverride = o.corrupted ? 'LOCK_STORE_CORRUPTED' : 'ROLLBACK_FAILED';
  if (o.corrupted) e.lockStoreCorrupted = true;
  if (o.matchedBy) e.matchedBy = o.matchedBy;
  if (o.entry && o.entry.lockedAt) e.lockedAt = o.entry.lockedAt;
  if (o.entry && o.entry.idempotencyKey) e.lockedIdempotencyKey = o.entry.idempotencyKey;
  return e;
}
function cePad_(n) { return (n < 10 ? '0' : '') + n; }
function ceKstIso_(d) {
  var k = new Date(d.getTime() + CE_KST_OFFSET_MS);
  return k.getUTCFullYear() + '-' + cePad_(k.getUTCMonth() + 1) + '-' + cePad_(k.getUTCDate()) + 'T' +
    cePad_(k.getUTCHours()) + ':' + cePad_(k.getUTCMinutes()) + ':' + cePad_(k.getUTCSeconds()) + '+09:00';
}
function ceUtcIso_(d) { return d.toISOString().replace(/\.\d{3}Z$/, 'Z'); }
function ceAddYearsKst_(d, years) {
  var kstMs = d.getTime() + CE_KST_OFFSET_MS;
  var k = new Date(kstMs);
  var y = k.getUTCFullYear() + years, m = k.getUTCMonth(), day = k.getUTCDate();
  var probe = new Date(Date.UTC(y, m, day, k.getUTCHours(), k.getUTCMinutes(), k.getUTCSeconds()));
  if (probe.getUTCMonth() !== m) probe = new Date(Date.UTC(y, m, 28, k.getUTCHours(), k.getUTCMinutes(), k.getUTCSeconds())); // 2/29 → 2/28
  return new Date(probe.getTime() - CE_KST_OFFSET_MS);
}
function ceKstHour_(d) { return new Date(d.getTime() + CE_KST_OFFSET_MS).getUTCHours(); }
function ceFnv1a_(str) { // 클라이언트(bpick-consent.js)와 동일: UTF-16 코드 유닛 FNV-1a 32bit
  var h = 0x811c9dc5, s = String(str || '');
  for (var i = 0; i < s.length; i++) {
    h ^= s.charCodeAt(i);
    h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
  }
  return ('00000000' + h.toString(16)).slice(-8);
}
function ceSha256_(str) {
  var bytes = Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, String(str), Utilities.Charset.UTF_8);
  return bytes.map(function (b) { var v = (b < 0 ? b + 256 : b).toString(16); return v.length < 2 ? '0' + v : v; }).join('');
}
function ceCanonical_(obj) { // Python canonical_json(sort_keys, compact) 과 동일 규칙의 안정 직렬화(평면 객체 기준)
  var keys = Object.keys(obj).sort();
  var parts = keys.map(function (k) { return JSON.stringify(k) + ':' + JSON.stringify(obj[k] === undefined ? null : obj[k]); });
  return '{' + parts.join(',') + '}';
}

/* ------------------------------ 서버 시각 (클라이언트 조작 차단) ------------------------------ */
function ceTestEnv_() {
  try { return ceProps_().getProperty('CONSENT_EVENTS_TEST_MODE') === 'true'; } catch (e) { return false; }
}
function ceServerNow_() {
  // 운영 후보: 항상 서버 시각(new Date())만 사용. body.now / clientTimestamp 등 클라이언트 값은 어디에서도 쓰지 않는다.
  if (CE_TEST_NOW_OVERRIDE_ && ceTestEnv_()) return new Date(CE_TEST_NOW_OVERRIDE_.getTime());
  return new Date();
}
/**
 * 격리 테스트 전용 시간 주입 — ScriptProperties.CONSENT_EVENTS_TEST_MODE=true 인 테스트 프로젝트에서만 동작.
 * 운영 후보 환경(플래그 미설정)에서는 항상 TEST_MODE_REQUIRED 로 거부된다.
 */
function ceTestSetNowForIsolatedTest_(iso) {
  if (!ceTestEnv_()) throw ceErr_('TEST_MODE_REQUIRED', '격리 테스트 환경(CONSENT_EVENTS_TEST_MODE=true)에서만 테스트 시각 주입이 허용됩니다', 403);
  CE_TEST_NOW_OVERRIDE_ = iso ? new Date(iso) : null;
  return ceUtcIso_(ceServerNow_());
}
/** 격리 테스트 전용 부분 저장 실패 주입(K번째 1-based 레코드 쓰기 실패) — 테스트 모드에서만 허용. */
function ceTestFailWriteAtForIsolatedTest_(k) {
  if (!ceTestEnv_()) throw ceErr_('TEST_MODE_REQUIRED', '격리 테스트 환경에서만 실패 주입이 허용됩니다', 403);
  CE_TEST_FAIL_WRITE_AT_ = k || null;
  return CE_TEST_FAIL_WRITE_AT_;
}
/** 격리 테스트 전용 롤백 실패 주입(저장 실패 후 롤백마저 실패하는 상황) — 테스트 모드에서만 허용. */
function ceTestFailRollbackForIsolatedTest_(flag) {
  if (!ceTestEnv_()) throw ceErr_('TEST_MODE_REQUIRED', '격리 테스트 환경에서만 실패 주입이 허용됩니다', 403);
  CE_TEST_FAIL_ROLLBACK_ = flag !== false;
  return CE_TEST_FAIL_ROLLBACK_;
}

/* ------------------------------ 원자적 잠금 ------------------------------ */
function ceWithLock_(fn) {
  // 중복 접수 검사(idempotencyKey) → 검증 → 저장 전체를 같은 스크립트 잠금 범위 안에서 수행한다.
  // ■ 주의(LOCK_TIMEOUT 원인 수정): Apps Script Lock.waitLock(timeout) 은 성공 시 undefined 를 반환하고
  //   타임아웃 시에만 예외를 던진다(반환값 boolean 이 아님). 이전 코드는 waitLock 반환값을 boolean 으로
  //   오해해 부정 조건으로 검사했기 때문에 잠금을 정상 획득해도 항상 참이 되어 실제 LockService 환경에서
  //   LOCK_TIMEOUT 을 던졌다. → 타임아웃은 try/catch 로 판정하고, 획득 후 hasLock() 으로 재확인한다.
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(30000);
  } catch (e) {
    throw ceErr_('LOCK_TIMEOUT', '원장 잠금 대기 시간 초과: ' + (e && e.message ? e.message : e), 503);
  }
  if (typeof lock.hasLock === 'function' && !lock.hasLock()) {
    throw ceErr_('LOCK_TIMEOUT', '원장 잠금 획득 실패', 503);
  }
  try {
    return fn();
  } finally {
    try { if (typeof SpreadsheetApp !== 'undefined' && typeof SpreadsheetApp.flush === 'function') SpreadsheetApp.flush(); } catch (e2) {}
    try { lock.releaseLock(); } catch (e3) {}
  }
}

/* ------------------------------ 원장 append (fail-closed · 부분 실패 롤백) ------------------------------ */
function ceAppendRecords_(rows) {
  // 호출자가 ceWithLock_() 잠금을 보유한 상태에서만 호출한다.
  var sh = ceSheet_();
  var lastRow = sh.getLastRow();
  var prevHash = CE_GENESIS, seq = 0;
  if (lastRow >= 2) {
    var lastVals = sh.getRange(lastRow, 1, 1, CE_COLUMNS.length).getValues()[0];
    seq = Number(lastVals[0]) || (lastRow - 1);
    prevHash = String(lastVals[CE_COLUMNS.length - 1] || CE_GENESIS);
  }
  var headHashBefore = prevHash;
  var startRow = lastRow + 1;
  var out = [];
  var written = 0;
  for (var i = 0; i < rows.length; i++) {
    try {
      if (CE_TEST_FAIL_WRITE_AT_ !== null && (i + 1) === CE_TEST_FAIL_WRITE_AT_) {
        CE_TEST_FAIL_WRITE_AT_ = null;
        throw ceErr_('STORAGE_WRITE_FAILED', '부분 저장 실패 시뮬레이션(테스트): ' + (i + 1) + '/' + rows.length + '번째 레코드 쓰기 실패', 503);
      }
      seq += 1;
      var rec = {}; CE_COLUMNS.forEach(function (c) { rec[c] = rows[i][c] === undefined ? '' : rows[i][c]; });
      rec.ledgerSeq = seq; rec.prevHash = prevHash;
      var withoutHash = {}; CE_COLUMNS.forEach(function (c) { if (c !== 'recordHash') withoutHash[c] = rec[c]; });
      rec.recordHash = ceSha256_(ceCanonical_(withoutHash));
      var arr = CE_COLUMNS.map(function (c) { return rec[c]; });
      sh.appendRow(arr);
      written += 1;
      // read-back 검증: 방금 쓴 줄의 recordHash 가 일치해야 성공
      var verifyRow = sh.getLastRow();
      var back = sh.getRange(verifyRow, 1, 1, CE_COLUMNS.length).getValues()[0];
      if (String(back[CE_COLUMNS.length - 1]) !== rec.recordHash || Number(back[0]) !== seq) {
        throw ceErr_('STORAGE_WRITE_FAILED', 'read-back 검증 실패(fail-closed)', 503);
      }
      prevHash = rec.recordHash; out.push(rec);
    } catch (e) {
      var rbOk = ceRollbackRows_(sh, startRow, written, headHashBefore);
      var err = ceErr_('STORAGE_WRITE_FAILED', '저장 실패 — 불완전 접수 롤백(' + (rbOk ? 'FAILED_ROLLED_BACK' : 'ROLLBACK_FAILED') + '): ' + e.message, 503);
      err.rollbackStatus = rbOk ? 'FAILED_ROLLED_BACK' : 'ROLLBACK_FAILED';
      err.rolledBack = rbOk; err.committed = false; err.failedAt = i + 1; err.batchSize = rows.length;
      throw err;
    }
  }
  return out;
}
function ceRollbackRows_(sh, startRow, written, expectedHeadHash) {
  // 이번 실패 트랜잭션에서만 append 된 행(커밋된 원장 레코드 아님)을 제거해 부분 저장을 되돌린다.
  if (CE_TEST_FAIL_ROLLBACK_) { CE_TEST_FAIL_ROLLBACK_ = false; return false; } // 격리 테스트 전용 롤백 실패 주입
  try {
    if (written > 0) sh.deleteRows(startRow, written);
    var last = sh.getLastRow();
    var head = CE_GENESIS;
    if (last >= 2) {
      var v = sh.getRange(last, 1, 1, CE_COLUMNS.length).getValues()[0];
      head = String(v[CE_COLUMNS.length - 1] || CE_GENESIS);
    }
    return head === expectedHeadHash;
  } catch (e2) { return false; }
}

function ceFindRowByIdempotency_(key) {
  var sh = ceSheet_(); var last = sh.getLastRow();
  if (last < 2) return null;
  var col = CE_COLUMNS.indexOf('idempotencyKey') + 1;
  var vals = sh.getRange(2, 1, last - 1, CE_COLUMNS.length).getValues();
  for (var i = 0; i < vals.length; i++) {
    if (String(vals[i][col - 1]) === String(key)) {
      var rec = {}; CE_COLUMNS.forEach(function (c, j) { rec[c] = vals[i][j]; });
      return rec;
    }
  }
  return null;
}
function ceCountRowsByIdempotency_(key) {
  try {
    var sh = ceSheet_(); var last = sh.getLastRow();
    if (last < 2) return 0;
    var col = CE_COLUMNS.indexOf('idempotencyKey') + 1;
    var vals = sh.getRange(2, col, last - 1, 1).getValues(); var n = 0;
    for (var i = 0; i < vals.length; i++) if (String(vals[i][0]) === String(key)) n++;
    return n;
  } catch (e) { return 0; }
}
function ceFindRowByEventId_(eventId) {
  var sh = ceSheet_(); var last = sh.getLastRow();
  if (last < 2) return null;
  var vals = sh.getRange(2, 1, last - 1, CE_COLUMNS.length).getValues();
  for (var i = 0; i < vals.length; i++) {
    if (String(vals[i][CE_COLUMNS.indexOf('eventId')]) === String(eventId)) {
      var rec = {}; CE_COLUMNS.forEach(function (c, j) { rec[c] = vals[i][j]; });
      return rec;
    }
  }
  return null;
}

function ceValidateEvent_(ev) {
  var docs = ceDocs_();
  var doc = docs[ev.documentType];
  if (!doc) throw ceErr_('UNKNOWN_DOCUMENT', '알 수 없는 동의 문서 유형', 422);
  if (!ev.documentVersion) throw ceErr_('CONSENT_VERSION_MISSING', '동의 문서 버전 누락', 422);
  if (ev.documentVersion !== doc.version || ev.documentVersion !== CE_RULES.consentVersion) throw ceErr_('STALE_VERSION', '동의 문서 버전 불일치', 409);
  if (ev.purposeCode && ev.purposeCode !== doc.purposeCode) throw ceErr_('PURPOSE_MISMATCH', '동의 목적 코드 불일치', 422);
  if (String(ev.displayedTextHash || '').toLowerCase() !== doc.fnv1a) throw ceErr_('HASH_MISMATCH', '동의 원문 해시 불일치', 422);
  if (['GRANTED', 'DENIED', 'WITHDRAWN'].indexOf(ev.decision) < 0) throw ceErr_('INVALID_DECISION', '허용되지 않은 결정', 422);
  if (ev.eventId && ceFindRowByEventId_(ev.eventId)) throw ceErr_('DUPLICATE_EVENT', '이미 기록된 eventId', 409);
  if (ev.decision === 'WITHDRAWN') {
    var prior = ceFindRowByEventId_(ev.priorEventId || '');
    if (!prior) throw ceErr_('PRIOR_EVENT_NOT_FOUND', '철회 대상 이전 이벤트 없음', 404);
    if (prior.documentType !== ev.documentType) throw ceErr_('PRIOR_DOCUMENT_MISMATCH', '이전 이벤트 문서 유형 불일치', 422);
    if (prior.decision === 'WITHDRAWN') throw ceErr_('ALREADY_WITHDRAWN', '이미 철회된 이벤트', 409);
  }
  return doc;
}

function ceBuildRow_(ev, doc, meta) {
  var now = meta.now; // 서버 시각(ceServerNow_)만 전달된다
  return {
    eventId: ev.eventId || ('evt_' + Math.random().toString(36).slice(2, 10)),
    intakeId: meta.intakeId || ev.intakeId || '',
    subjectRef: meta.subjectRef || ev.subjectRef || 'anonymous',
    businessId: ev.businessId || '', recipientId: ev.recipientId || '', pageId: ev.pageId || meta.pageId || '',
    purposeCode: ev.purposeCode || doc.purposeCode, legalBasisCode: ev.legalBasisCode || 'CONSENT',
    documentType: ev.documentType, documentVersion: doc.version, displayedTextHash: doc.fnv1a, documentTextSha256: doc.sha256,
    decision: ev.decision, channel: ev.channel || '', method: ev.method || 'WEB', evidenceRef: ev.evidenceRef || '',
    actorRole: ev.actorRole || 'DATA_SUBJECT', priorEventId: ev.priorEventId || '',
    retentionClass: ev.retentionClass || (['PRIVACY_CONSENT_MARKETING', 'PRIVACY_CONSENT_AD_RECEIPT', 'PRIVACY_CONSENT_CROSS_SHARE'].indexOf(ev.documentType) >= 0 ? 'MARKETING_MAX_2Y' : 'CONSULT_END_PLUS_90D'),
    approvalStatus: CE_RULES.approvalStatus, idempotencyKey: meta.idempotencyKey || '', intakePayloadHash: meta.payloadHash || '',
    scopeProducts: ceScopeJson_(ev.products), scopeChannels: ceScopeJson_(ev.channels),
    clientTimestampUtc: (ev.clientTimestamp && ev.clientTimestamp.utc) || '', clientTimestampKst: (ev.clientTimestamp && ev.clientTimestamp.kst) || '',
    serverTimestampUtc: ceUtcIso_(now), serverTimestampKst: ceKstIso_(now), recordedAt: ceKstIso_(now)
  };
}

/* ------------------------------ API 진입점 ------------------------------ */
function doPost(e) {
  try {
    var body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    var token = ceProps_().getProperty('CONSENT_EVENTS_TOKEN');
    if (!token || body.token !== token) return ceJson_({ ok: false, code: 'UNAUTHORIZED', message: '호출 토큰 불일치', httpStatus: 401 });
    var action = body.action;
    // 클라이언트가 보낸 body.now / body.serverTimestamp / clientTimestamp 는 기록 시각·만료·조용시간 판정에 쓰지 않는다.
    if (action === 'intake') return ceJson_(ceWithLock_(function () { return ceIntake_(body.intake || {}); }));
    if (action === 'consentEvent') return ceJson_(ceWithLock_(function () { return ceAppendSingle_(body.event || body); }));
    if (action === 'withdraw') return ceJson_(ceWithLock_(function () { return ceWithdraw_(body); }));
    if (action === 'gateAd') return ceJson_(ceCanSendAdsLedger_(body.record || body));
    if (action === 'gateMarketingMessage') return ceJson_(ceCanSendMarketingMessageLedger_(body.request || body));
    if (action === 'gateCrossShare') return ceJson_(ceCanCrossShareLedger_(body.comboId, body.record || body));
    if (action === 'consentState') return ceJson_(ceConsentState_(body.subjectRef || ''));
    if (action === 'gateMobileSales') return ceJson_(ceGuardMobileSales_(body.payload || {}) || { ok: true });
    if (action === 'retentionEvaluate') return ceJson_(ceEvaluateRetention_(body.record || {}));
    return ceJson_({ ok: false, code: 'UNKNOWN_ACTION', httpStatus: 400 });
  } catch (err) {
    var out = {
      ok: false, code: err.code || 'INTERNAL_ERROR_FAIL_CLOSED',
      status: err.rollbackStatus || 'FAILED', httpStatus: err.status || 500, message: err.message,
      committed: err.committed === true ? true : false
    };
    if (err.rollbackStatus) { out.rolledBack = err.rolledBack === true; out.failedAt = err.failedAt; out.batchSize = err.batchSize; }
    if (err.idempotencyState) { out.idempotencyState = err.idempotencyState; out.retryable = err.retryable === true; }
    if (err.manualReviewRequired) { out.manualReviewRequired = true; }
    if (err.adminAlert) { out.adminAlert = true; }
    if (err.warning) { out.warning = err.warning; }
    if (err.locked) { out.locked = true; }
    if (err.lockedAt) { out.lockedAt = err.lockedAt; }
    if (err.lockStoreCorrupted) { out.lockStoreCorrupted = true; }
    if (err.matchedBy) { out.matchedBy = err.matchedBy; }
    if (err.lockedIdempotencyKey) { out.lockedIdempotencyKey = err.lockedIdempotencyKey; }
    if (err.statusOverride) { out.status = err.statusOverride; }
    return ceJson_(out);
  }
}
function ceJson_(obj) {
  // Apps Script 웹앱은 HTTP 상태코드를 제어할 수 없으므로 본문의 ok:false / code / status / httpStatus 로 fail-closed 판정한다.
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function ceAppendSingle_(ev) {
  ev = ev || {};
  // 잠금 저장소 손상·잠긴 접수/고객(다른 요청 키 우회 포함)은 단건 이벤트도 fail-closed 차단
  var hit = ceFindManualReviewLock_({ idempotencyKey: ev.idempotencyKey, requestId: ev.requestId, customerId: ev.customerId,
    subjectRef: (ev.subjectRef && ev.subjectRef !== 'anonymous') ? ev.subjectRef : null, intakeId: ev.intakeId });
  if (hit) throw ceLedgerLockError_(ev.idempotencyKey || (hit.entry && hit.entry.idempotencyKey) || null,
    { matchedBy: hit.matchedBy, entry: hit.entry, corrupted: hit.matchedBy === 'LOCK_STORE_CORRUPTED' });
  var now = ceServerNow_(); // 서버 시각만 사용(클라이언트 body.now / serverTimestamp 무시)
  var doc = ceValidateEvent_(ev);
  var rec = ceBuildRow_(ev, doc, { now: now });
  return { ok: true, record: ceAppendRecords_([rec])[0] };
}

function ceWithdraw_(body) {
  var prior = ceFindRowByEventId_(body.priorEventId || '');
  if (!prior) throw ceErr_('PRIOR_EVENT_NOT_FOUND', '철회 대상 이전 이벤트 없음', 404);
  if (prior.decision === 'WITHDRAWN') throw ceErr_('ALREADY_WITHDRAWN', '이미 철회된 이벤트', 409);
  var hit = ceFindManualReviewLock_({ idempotencyKey: prior.idempotencyKey, subjectRef: prior.subjectRef, intakeId: prior.intakeId });
  if (hit) throw ceLedgerLockError_(prior.idempotencyKey || null,
    { matchedBy: hit.matchedBy, entry: hit.entry, corrupted: hit.matchedBy === 'LOCK_STORE_CORRUPTED' });
  var doc = ceDocs_()[prior.documentType];
  var ev = {
    eventId: body.eventId || ('evt_wd_' + Math.random().toString(36).slice(2, 10)),
    documentType: prior.documentType, documentVersion: prior.documentVersion, purposeCode: prior.purposeCode,
    displayedTextHash: doc.fnv1a, decision: 'WITHDRAWN', businessId: prior.businessId, recipientId: prior.recipientId,
    pageId: body.pageId || prior.pageId, evidenceRef: body.evidenceRef || 'WITHDRAW_REQUEST',
    priorEventId: prior.eventId, method: body.method || 'WEB', clientTimestamp: body.clientTimestamp
  };
  var now = ceServerNow_(); // 서버 시각만 사용
  var rec = ceBuildRow_(ev, doc, { now: now, subjectRef: prior.subjectRef, intakeId: prior.intakeId });
  return { ok: true, record: ceAppendRecords_([rec])[0] };
}

function ceIntake_(p) {
  // ceWithLock_ 잠금 보유 상태에서 호출된다: 중복 검사 → 검증 → 저장이 같은 잠금 범위.
  p = p || {};
  // 1) idempotencyKey 미전달 요청에서도 잠금 저장소 손상 여부를 먼저 확인한다(손상 시 즉시 fail-closed).
  if (ceLockStoreCorrupted_()) throw ceLedgerLockError_(null, { corrupted: true, matchedBy: 'LOCK_STORE_CORRUPTED' });
  var idem = p.idempotencyKey || p.requestId;
  if (!idem) throw ceErr_('IDEMPOTENCY_KEY_REQUIRED', 'idempotencyKey(또는 requestId) 필요', 400);
  var subjectRef = 'sub_' + ceSha256_('bpick-test-salt:' + String(p.phone || '')).slice(0, 16);
  // 2) idempotencyKey 뿐 아니라 requestId·customerId·subjectRef(고객) 인덱스로도 잠금을 확인해
  //    부분 저장·복구 실패로 오염된 접수·고객이 다른 요청 키로 우회 접수하지 못하게 차단한다.
  var hit0 = ceFindManualReviewLock_({ idempotencyKey: idem, requestId: p.requestId, customerId: p.customerId, subjectRef: subjectRef });
  if (hit0) throw ceLedgerLockError_(idem, { matchedBy: hit0.matchedBy, entry: hit0.entry });
  if (ceIsManualReviewLocked_(idem)) {
    // 잠긴 키(저장 실패 + 롤백 실패)는 자동 재시도 없이 즉시 차단 + 관리자 수동 점검 경고.
    var le = ceErr_('MANUAL_REVIEW_LOCKED', '원장 저장 실패·롤백 실패로 잠긴 idempotencyKey 입니다. 관리자 수동 점검 전까지 자동 재시도·후속 처리가 차단됩니다.', 503);
    le.idempotencyState = 'MANUAL_REVIEW_LOCKED'; le.retryable = false; le.manualReviewRequired = true;
    le.adminAlert = true; le.locked = true; le.warning = CE_MANUAL_REVIEW_WARNING_;
    le.statusOverride = 'ROLLBACK_FAILED';
    throw le;
  }
  var payloadHash = ceSha256_(JSON.stringify([p.name, p.phone, p.interest, p.detail, p.businessId, p.pageId, p.consentVersion, p.consents || {}, (p.consentEvents || []).map(function (e) { return e.documentType; })]));
  var existing = ceFindRowByIdempotency_(idem);
  if (existing) {
    if (String(existing.intakePayloadHash) === payloadHash) return { ok: true, dedupe: true, intakeId: existing.intakeId, idempotencyState: 'COMMITTED' };
    throw ceErr_('IDEMPOTENCY_CONFLICT', '같은 idempotencyKey 로 다른 내용의 접수가 이미 처리됨', 409);
  }
  var mg = ceGuardMobileSales_(p);
  if (mg) throw ceErr_(mg.code, mg.message, 422);
  if (p.consentVersion !== CE_RULES.consentVersion) throw ceErr_('STALE_VERSION', '최신 동의 문구 재표시 필요', 409);
  if (!((p.consents || {}).requiredPrivacy || {}).granted) throw ceErr_('REQUIRED_CONSENT_MISSING', '필수 상담 동의 필요', 422);
  var events = p.consentEvents || [];
  if (!events.length) throw ceErr_('CONSENT_EVENTS_MISSING', '동의 이력 이벤트 없음', 422);
  var hasReq = events.some(function (e) { return e.documentType === 'PRIVACY_CONSENT_INTAKE' && e.decision === 'GRANTED'; });
  if (!hasReq) throw ceErr_('REQUIRED_CONSENT_MISSING', '필수 상담 동의(GRANTED) 이벤트 없음', 422);
  var now = ceServerNow_(); // 서버 시각만 부여 (body.now 무시)
  var intakeId = 'IN-' + (new Date(now.getTime() + CE_KST_OFFSET_MS)).toISOString().slice(0, 10).replace(/-/g, '') + '-' + Math.random().toString(36).slice(2, 8).toUpperCase();
  var rows = events.map(function (e) {
    var doc = ceValidateEvent_(e);
    return ceBuildRow_(e, doc, { now: now, intakeId: intakeId, subjectRef: subjectRef, idempotencyKey: idem, payloadHash: payloadHash, pageId: p.pageId });
  });
  try {
    var built = ceAppendRecords_(rows);
  } catch (e) {
    if (e && e.code === 'STORAGE_WRITE_FAILED') {
      if (e.rollbackStatus === 'ROLLBACK_FAILED') {
        // 롤백마저 실패 → idempotencyKey·requestId·customerId·subjectRef 인덱스를 MANUAL_REVIEW_LOCKED 로 영속 잠금
        var lockEntry = ceLockManualReview_(idem, 'STORAGE_WRITE_FAILED_ROLLBACK_FAILED',
          { requestId: p.requestId, customerId: p.customerId, subjectRef: subjectRef, contaminatedRecords: ceCountRowsByIdempotency_(idem) });
        e.idempotencyState = 'MANUAL_REVIEW_LOCKED'; e.retryable = false; e.manualReviewRequired = true;
        e.adminAlert = true; e.locked = true; e.warning = CE_MANUAL_REVIEW_WARNING_;
        e.lockedAt = lockEntry.lockedAt; e.statusOverride = 'ROLLBACK_FAILED';
      } else {
        // 실패 상태 관리/원복: 이번 배치는 전부 롤백됐으므로 같은 idempotencyKey 로 재시도 가능(중복 접수로 막지 않음)
        e.idempotencyState = 'ROLLED_BACK'; e.retryable = true; e.manualReviewRequired = false;
      }
    }
    throw e;
  }
  return { ok: true, dedupe: false, intakeId: intakeId, events: built.length, subjectRef: subjectRef, idempotencyState: 'COMMITTED' };
}

/* ------------------------------ 서버 원장 기반 최신 상태 조회/판정 (2차 검수 항목 3) ------------------------------ */
function ceLedgerLatestConsent_(subjectRef, documentType) {
  if (!subjectRef) return null;
  var sh = ceSheet_(); var last = sh.getLastRow();
  if (last < 2) return null;
  var vals = sh.getRange(2, 1, last - 1, CE_COLUMNS.length).getValues();
  var idx = {}; CE_COLUMNS.forEach(function (c, i) { idx[c] = i; });
  var evs = [];
  for (var i = 0; i < vals.length; i++) {
    if (String(vals[i][idx.subjectRef]) === String(subjectRef) && String(vals[i][idx.documentType]) === String(documentType)) evs.push(vals[i]);
  }
  if (!evs.length) return null;
  evs.sort(function (a, b) { return Number(a[idx.ledgerSeq]) - Number(b[idx.ledgerSeq]); });
  var lastEv = evs[evs.length - 1];
  var decision = String(lastEv[idx.decision]);
  var out = {
    documentType: documentType, decision: decision, state: decision,
    eventId: String(lastEv[idx.eventId] || ''), ledgerSeq: Number(lastEv[idx.ledgerSeq]),
    intakeId: String(lastEv[idx.intakeId] || ''), businessId: String(lastEv[idx.businessId] || ''),
    recipientId: String(lastEv[idx.recipientId] || ''), channel: String(lastEv[idx.channel] || ''),
    documentVersion: String(lastEv[idx.documentVersion] || ''),
    documentTextHash: String(lastEv[idx.displayedTextHash] || ''),
    evidenceRef: String(lastEv[idx.evidenceRef] || ''),
    products: ceScopeList_(lastEv[idx.scopeProducts]), channels: ceScopeList_(lastEv[idx.scopeChannels]),
    grantedAt: null, withdrawnAt: null, requiredPrivacyGranted: false,
    idempotencyKey: String(lastEv[idx.idempotencyKey] || ''), requestId: '',
    subjectRef: String(lastEv[idx.subjectRef] || ''),
    relatedIdempotencyKeys: (function () {
      var a = [], seen = {};
      for (var q = 0; q < evs.length; q++) {
        var k = String(evs[q][idx.idempotencyKey] || '');
        if (k && !seen[k]) { seen[k] = 1; a.push(k); }
      }
      return a;
    })()
  };
  if (decision === 'GRANTED') {
    out.grantedAt = String(lastEv[idx.recordedAt] || '');
  }
  if (decision === 'WITHDRAWN') {
    out.withdrawnAt = String(lastEv[idx.recordedAt] || '');
    for (var g = evs.length - 1; g >= 0; g--) {
      if (String(evs[g][idx.decision]) === 'GRANTED') {
        out.grantedAt = String(evs[g][idx.recordedAt] || '');
        // 철회 이벤트에는 범위가 없을 수 있으므로 직전 GRANTED 이벤트의 동의 범위를 보존한다(범위 검증용).
        if (out.products === null) out.products = ceScopeList_(evs[g][idx.scopeProducts]);
        if (out.channels === null) out.channels = ceScopeList_(evs[g][idx.scopeChannels]);
        break;
      }
    }
  }
  for (var r = 0; r < vals.length; r++) {
    if (String(vals[r][idx.subjectRef]) === String(subjectRef) && String(vals[r][idx.documentType]) === 'PRIVACY_CONSENT_INTAKE') {
      out.requiredPrivacyGranted = String(vals[r][idx.decision]) === 'GRANTED';
    }
  }
  return out;
}
function ceConfigBlockCode_(code) { return CE_CONFIG_BLOCK_CODES_.indexOf(code) >= 0; }
function ceLedgerAuthFields_(state, documentType) {
  // 원장 최신 상태를 기존 게이트 레코드 형식으로 변환한다. 클라이언트 값은 섞지 않는다.
  var f = { documentType: documentType, documentVersion: state.documentVersion, consentVersion: state.documentVersion,
    documentTextHash: state.documentTextHash, evidenceRef: state.evidenceRef, intakeId: state.intakeId,
    requiredPrivacyGranted: state.requiredPrivacyGranted };
  if (state.decision === 'GRANTED') { f.decision = 'GRANTED'; f.grantedAt = state.grantedAt; f.withdrawnAt = null; }
  else if (state.decision === 'WITHDRAWN') { f.decision = 'GRANTED'; f.grantedAt = state.grantedAt; f.withdrawnAt = state.withdrawnAt; }
  else { f.decision = state.decision === 'DENIED' ? 'DENIED' : 'NONE'; f.grantedAt = null; f.withdrawnAt = null; }
  return f;
}
function ceNoConsentProbe_(r) {
  var probe = {}; Object.keys(r || {}).forEach(function (k) { probe[k] = r[k]; });
  probe.decision = 'NONE'; probe.grantedAt = null; probe.withdrawnAt = null; probe.documentTextHash = null;
  probe.consentVersion = null; probe.documentVersion = null; probe.evidenceRef = null; probe.intakeId = null;
  probe.requiredPrivacyGranted = false;
  return probe;
}
function ceCanSendAdsLedger_(record) {
  // 클라이언트 동의 플래그(decision=GRANTED, marketingOptIn=true 등)는 무시하고 원장 최신 상태로만 판정한다.
  var r = record || {};
  var lg_ = ceLedgerLockGate_(r, null);
  if (lg_) return lg_;
  var t = ceServerNow_();
  var state = r.subjectRef ? ceLedgerLatestConsent_(r.subjectRef, 'PRIVACY_CONSENT_AD_RECEIPT') : null;
  if (!state) {
    var b = ceCanSendAds_(ceNoConsentProbe_(r), t);
    if (ceConfigBlockCode_(b.code)) { b.source = 'SERVER_LEDGER'; b.ledgerConsentState = 'NONE'; return b; }
    var g0 = ceGate_('LEDGER_CONSENT_MISSING', '원장에 광고 수신 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 발송 차단');
    g0.source = 'SERVER_LEDGER'; g0.ledgerConsentState = 'NONE'; return g0;
  }
  lg_ = ceLedgerLockGate_(null, [state]);
  if (lg_) return lg_;
  var auth = {}; Object.keys(r).forEach(function (k) { auth[k] = r[k]; });
  var f = ceLedgerAuthFields_(state, 'PRIVACY_CONSENT_AD_RECEIPT');
  Object.keys(f).forEach(function (k) { auth[k] = f[k]; });
  // 원장 정본 범위만 사용 — 원장에 범위가 없으면 빈 목록으로 두어 스코프 위반으로 차단(최종 보완 1)
  auth.products = (state.products instanceof Array) ? state.products.slice() : [];
  auth.channels = (state.channels instanceof Array) ? state.channels.slice() : [];
  var res = ceCanSendAds_(auth, t);
  var scopeRes = ceScopeGateResult_(res, r, [state], true);
  if (scopeRes) res = scopeRes;
  res.source = 'SERVER_LEDGER'; res.ledgerConsentState = state.decision; res.ledgerEventId = state.eventId;
  return res;
}
function ceCanCrossShareLedger_(comboId, record) {
  var r = record || {};
  var lg_ = ceLedgerLockGate_(r, null);
  if (lg_) return lg_;
  var t = ceServerNow_();
  var state = r.subjectRef ? ceLedgerLatestConsent_(r.subjectRef, 'PRIVACY_CONSENT_CROSS_SHARE') : null;
  if (!state) {
    var b = ceCanCrossShare_(comboId, ceNoConsentProbe_(r), t);
    if (ceConfigBlockCode_(b.code)) { b.source = 'SERVER_LEDGER'; b.ledgerConsentState = 'NONE'; return b; }
    var g0 = ceGate_('NO_CROSS_SHARE_CONSENT', '원장에 교차마케팅 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 차단');
    g0.source = 'SERVER_LEDGER'; g0.ledgerConsentState = 'NONE'; return g0;
  }
  lg_ = ceLedgerLockGate_(null, [state]);
  if (lg_) return lg_;
  var auth = {}; Object.keys(r).forEach(function (k) { auth[k] = r[k]; });
  var f = ceLedgerAuthFields_(state, 'PRIVACY_CONSENT_CROSS_SHARE');
  Object.keys(f).forEach(function (k) { auth[k] = f[k]; });
  // 사업자·수령 사업자는 원장 기록이 정본
  auth.businessId = state.businessId; auth.recipientId = state.recipientId;
  var res = ceCanCrossShare_(comboId, auth, t);
  var scopeRes = ceCrossScopeGate_(res, r, state, comboId);
  if (scopeRes) res = scopeRes;
  res.source = 'SERVER_LEDGER'; res.ledgerConsentState = state.decision; res.ledgerEventId = state.eventId;
  return res;
}
function ceCanSendMarketingMessageLedger_(request) {
  var r = request || {};
  var lg_ = ceLedgerLockGate_(r, null);
  if (lg_) return lg_;
  var t = ceServerNow_();
  var mkState = r.subjectRef ? ceLedgerLatestConsent_(r.subjectRef, 'PRIVACY_CONSENT_MARKETING') : null;
  var adState = r.subjectRef ? ceLedgerLatestConsent_(r.subjectRef, 'PRIVACY_CONSENT_AD_RECEIPT') : null;
  if (!mkState || !adState) {
    var probe = {}; Object.keys(r).forEach(function (k) { probe[k] = r[k]; });
    probe.marketingConsent = ceNoConsentProbe_(r.marketingConsent || {});
    probe.adReceiptConsent = ceNoConsentProbe_(r.adReceiptConsent || {});
    var b = ceCanSendMarketingMessage_(probe, t);
    if (ceConfigBlockCode_(b.code)) { b.source = 'SERVER_LEDGER'; b.ledgerConsentState = 'NONE'; return b; }
    var g0 = ceGate_(mkState ? 'AD_RECEIPT_CONSENT_MISSING' : 'MARKETING_CONSENT_MISSING',
      '원장에 ' + (mkState ? '광고 수신' : '마케팅') + ' 동의 이력 없음 — 클라이언트 동의 값은 신뢰하지 않고 차단');
    g0.source = 'SERVER_LEDGER'; g0.ledgerConsentState = 'NONE'; return g0;
  }
  lg_ = ceLedgerLockGate_(null, [mkState, adState]);
  if (lg_) return lg_;
  var auth = {}; Object.keys(r).forEach(function (k) { auth[k] = r[k]; });
  var mk = {}; Object.keys(r.marketingConsent || {}).forEach(function (k) { mk[k] = r.marketingConsent[k]; });
  var mkF = ceLedgerAuthFields_(mkState, 'PRIVACY_CONSENT_MARKETING');
  Object.keys(mkF).forEach(function (k) { mk[k] = mkF[k]; });
  auth.marketingConsent = mk;
  var ad = {}; Object.keys(r.adReceiptConsent || {}).forEach(function (k) { ad[k] = r.adReceiptConsent[k]; });
  var adF = ceLedgerAuthFields_(adState, 'PRIVACY_CONSENT_AD_RECEIPT');
  Object.keys(adF).forEach(function (k) { ad[k] = adF[k]; });
  // 원장 정본 범위만 사용한다(원장에 없으면 빈 목록 → 스코프 위반 차단)
  ad.products = (adState.products instanceof Array) ? adState.products.slice() : [];
  ad.channels = (adState.channels instanceof Array) ? adState.channels.slice() : [];
  auth.adReceiptConsent = ad;
  var csState = null;
  if (r.sourceBusinessId && r.sourceBusinessId !== r.businessId) {
    csState = r.subjectRef ? ceLedgerLatestConsent_(r.subjectRef, 'PRIVACY_CONSENT_CROSS_SHARE') : null;
    if (csState) {
      var lg2_ = ceLedgerLockGate_(null, [csState]);
      if (lg2_) return lg2_;
    }
    var csAuth = {};
    Object.keys(r.crossShareConsent || {}).forEach(function (k) { csAuth[k] = r.crossShareConsent[k]; });
    if (csState) {
      var csF = ceLedgerAuthFields_(csState, 'PRIVACY_CONSENT_CROSS_SHARE');
      Object.keys(csF).forEach(function (k) { csAuth[k] = csF[k]; });
      csAuth.businessId = csState.businessId; csAuth.recipientId = csState.recipientId;
    } else {
      csAuth = ceNoConsentProbe_(csAuth); csAuth.businessId = ''; csAuth.recipientId = '';
    }
    auth.crossShareConsent = csAuth; auth.crossSharedConsentRequired = true;
  }
  var res = ceCanSendMarketingMessage_(auth, t);
  var scopeRes = ceScopeGateResult_(res, r, [mkState, adState], true);
  if (scopeRes) res = scopeRes;
  else if (csState && res.allowed !== true && (res.code === 'RECIPIENT_MISMATCH' || res.code === 'WRONG_SOURCE_BUSINESS')) res = ceGate_('BUSINESS_SCOPE_MISMATCH', '요청 교차 제공 사업자 범위가 원장 동의 범위와 불일치');
  res.source = 'SERVER_LEDGER';
  res.ledgerConsentState = { marketing: mkState.decision, adReceipt: adState.decision };
  return res;
}
function ceConsentState_(subjectRef) {
  var types = ['PRIVACY_CONSENT_INTAKE', 'PRIVACY_CONSENT_MARKETING', 'PRIVACY_CONSENT_AD_RECEIPT', 'PRIVACY_CONSENT_CROSS_SHARE'];
  var states = {};
  types.forEach(function (dt) {
    var s = ceLedgerLatestConsent_(subjectRef, dt);
    states[dt] = s ? { state: s.decision, grantedAt: s.grantedAt, withdrawnAt: s.withdrawnAt, eventId: s.eventId } : { state: 'NONE' };
  });
  return { ok: true, subjectRef: subjectRef, source: 'SERVER_LEDGER', states: states };
}

/* ------------------------------ 게이트 ------------------------------ */
function ceEvidenceGate_(e) {
  e = e || {};
  if (e.requiredPrivacyGranted !== true) return ceGate_('REQUIRED_CONSENT_EVIDENCE_MISSING', '필수 상담 동의 증빙 누락');
  if (!e.intakeId) return ceGate_('INTAKE_ID_MISSING', '고객 접수 ID 누락');
  if (!e.evidenceRef) return ceGate_('EVIDENCE_REF_MISSING', '동의 증빙 참조 누락');
  if (!e.documentTextHash || !/^[0-9a-f]{8,}$/i.test(String(e.documentTextHash))) return ceGate_('CONSENT_TEXT_HASH_MISSING', '동의 원문 해시 누락');
  var v = e.consentVersion || e.documentVersion;
  if (!v) return ceGate_('CONSENT_VERSION_MISSING', '동의 문구 버전 누락');
  if (v !== CE_RULES.consentVersion) return ceGate_('STALE_VERSION', '동의 문구 버전 불일치');
  return null;
}
function ceCanSendAds_(r, now) {
  var M = CE_RULES.marketing, t = (now instanceof Date) ? now : ceServerNow_(); // 서버 시각만 사용
  if (M.adSendEnabled !== true) return ceGate_('ADS_DISABLED', '실제 광고 발송 비활성');
  var svc = CE_RULES.services[r.product];
  if (!svc || svc.public !== true || svc.marketing !== true) return ceGate_('PRODUCT_NOT_ALLOWED', '공개·마케팅 허용 상품 아님');
  if (svc.businessId !== r.businessId) return ceGate_('BUSINESS_PRODUCT_MISMATCH', '상품과 사업자 불일치');
  if (!r.senderBusinessId || r.senderBusinessId !== r.businessId) return ceGate_('SENDER_MISMATCH', '발신 사업자 불일치');
  var ch = M.channels[r.channel];
  if (!ch || ch.enabled !== true) return ceGate_('CHANNEL_DISABLED', '채널 비활성');
  if (r.channel === 'SMS' && !ch.freeOptOut) return ceGate_('FREE_OPT_OUT_NOT_READY', '무료 수신거부 수단 미확정');
  if (ch.senderApproved !== true) return ceGate_('SENDER_NOT_APPROVED', '발신자 승인 전');
  if (r.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || r.decision !== 'GRANTED') return ceGate_('NO_CONSENT', '광고 수신 동의 없음');
  if (r.withdrawnAt) return ceGate_('WITHDRAWN', '수신 철회');
  if (!(r.products instanceof Array) || !r.products.length) return ceGate_('PRODUCT_CONSENT_LIST_MISSING', '동의한 상품 목록이 비어 있음 — 발송 차단');
  if (!(r.channels instanceof Array) || !r.channels.length) return ceGate_('CHANNEL_CONSENT_LIST_MISSING', '동의한 채널 목록이 비어 있음 — 발송 차단');
  var ev = ceEvidenceGate_(r); if (ev) return ev;
  if (CE_RULES.approvalStatus !== 'APPROVED' || CE_RULES.metaApprovalStatus !== 'APPROVED') return ceGate_('VERSION_NOT_APPROVED', '동의 문구 미승인');
  var g = new Date(r.grantedAt || '');
  if (isNaN(g.getTime())) return ceGate_('NO_GRANT_TIME', '유효한 동의 시각 없음');
  if (t.getTime() < g.getTime()) return ceGate_('INVALID_TIME', '동의 시각 이전');
  if (t.getTime() >= ceAddYearsKst_(g, M.marketingMaxYears).getTime()) return ceGate_('CONSENT_EXPIRED', '마케팅 동의 최대 2년 만료');
  var hr = ceKstHour_(t);
  if (hr >= CE_RULES.quietHours.startHour || hr < CE_RULES.quietHours.endHour) return ceGate_('QUIET_HOURS', '21시~08시 발송 차단');
  if (r.products.indexOf(r.product) < 0) return ceGate_('PRODUCT_NOT_CONSENTED', '동의한 상품 아님');
  if (r.channels.indexOf(r.channel) < 0) return ceGate_('CHANNEL_NOT_CONSENTED', '동의한 채널 아님');
  return { allowed: true, code: 'OK', reason: '' };
}
function ceFindCombo_(id) {
  for (var i = 0; i < CE_RULES.combinations.length; i++) if (CE_RULES.combinations[i].id === id) return CE_RULES.combinations[i];
  return null;
}
function ceCanCrossShare_(comboId, r, now) {
  var M = CE_RULES.marketing, t = (now instanceof Date) ? now : ceServerNow_(), combo = ceFindCombo_(comboId), r = r || {};
  if (!combo) return ceGate_('UNKNOWN_COMBINATION', '알 수 없는 조합');
  if (r.withdrawnAt) return ceGate_('WITHDRAWN', '교차마케팅 동의 철회 — 즉시 차단');
  var toSvc = CE_RULES.services[combo.toProduct];
  if (!toSvc || toSvc.public !== true) return ceGate_('TARGET_PRODUCT_BLOCKED', '대상 상품 판매·공개 승인 전 차단');
  var fromSvc = CE_RULES.services[combo.fromProduct];
  if (!fromSvc || fromSvc.businessId !== combo.fromBusinessId) return ceGate_('INVALID_COMBINATION', '조합 정의 오류');
  if (fromSvc.public !== true) return ceGate_('SOURCE_PRODUCT_BLOCKED', '송신 상품이 공개·승인 전');
  if (combo.transferType === 'THIRD_PARTY_PROVISION') { if (M.crossShareEnabled !== true) return ceGate_('CROSS_SHARE_DISABLED', '교차 공유 비활성'); }
  else if (M.crossProductEnabled !== true) return ceGate_('CROSS_PRODUCT_DISABLED', '상품 간 교차마케팅 비활성');
  if (r.documentType && r.documentType !== 'PRIVACY_CONSENT_CROSS_SHARE') return ceGate_('NO_CROSS_SHARE_CONSENT', '교차마케팅 별도 동의 아님');
  if (r.decision !== 'GRANTED') return ceGate_('NO_CROSS_SHARE_CONSENT', '교차마케팅 별도 동의 없음');
  if (combo.transferType === 'THIRD_PARTY_PROVISION') {
    if (r.recipientId !== combo.toBusinessId) return ceGate_('RECIPIENT_MISMATCH', '수령 사업자 불일치');
    if (r.businessId && r.businessId !== combo.fromBusinessId) return ceGate_('WRONG_SOURCE_BUSINESS', '송신 사업자 불일치');
  }
  if (combo.approved !== true || M.approvedCombinations.indexOf(combo.id) < 0) return ceGate_('COMBINATION_NOT_APPROVED', '조합 미승인');
  if (CE_RULES.approvalStatus !== 'APPROVED' || CE_RULES.metaApprovalStatus !== 'APPROVED') return ceGate_('VERSION_NOT_APPROVED', '동의 문구 미승인');
  var ev = ceEvidenceGate_(r); if (ev) return ev;
  var g = new Date(r.grantedAt || ''); if (isNaN(g.getTime())) return ceGate_('NO_GRANT_TIME', '유효한 동의 시각 없음');
  if (t.getTime() < g.getTime()) return ceGate_('INVALID_TIME', '동의 시각 이전');
  if (t.getTime() >= ceAddYearsKst_(g, M.marketingMaxYears).getTime()) return ceGate_('CONSENT_EXPIRED', '교차마케팅 동의 최대 2년 만료');
  return { allowed: true, code: 'OK', reason: '' };
}
function ceCanSendMarketingMessage_(req, now) {
  var M = CE_RULES.marketing, r = req || {}, t = (now instanceof Date) ? now : ceServerNow_();
  if (M.adSendEnabled !== true) return ceGate_('ADS_DISABLED', '광고 발송 비활성');
  var svc = CE_RULES.services[r.product];
  if (!svc || svc.public !== true || svc.marketing !== true) return ceGate_('PRODUCT_NOT_ALLOWED', '공개·마케팅 상품 아님');
  if (svc.businessId !== r.businessId) return ceGate_('BUSINESS_PRODUCT_MISMATCH', '상품·사업자 불일치');
  if (!r.senderBusinessId || r.senderBusinessId !== r.businessId) return ceGate_('SENDER_MISMATCH', '발신 사업자 불일치');
  var ch = M.channels[r.channel]; if (!ch || ch.enabled !== true) return ceGate_('CHANNEL_DISABLED', '채널 비활성');
  if (r.channel === 'SMS' && !ch.freeOptOut) return ceGate_('FREE_OPT_OUT_NOT_READY', '무료 수신거부 수단 미확정');
  if (ch.senderApproved !== true) return ceGate_('SENDER_NOT_APPROVED', '발신자 승인 전');
  if (CE_RULES.approvalStatus !== 'APPROVED' || CE_RULES.metaApprovalStatus !== 'APPROVED') return ceGate_('VERSION_NOT_APPROVED', '동의 문구 미승인');
  var mk = r.marketingConsent || {};
  if (mk.documentType !== 'PRIVACY_CONSENT_MARKETING' || mk.decision !== 'GRANTED') return ceGate_('MARKETING_CONSENT_MISSING', '마케팅 동의 없음');
  if (mk.withdrawnAt) return ceGate_('MARKETING_WITHDRAWN', '마케팅 동의 철회');
  var ev = ceEvidenceGate_(mk); if (ev) return ev;
  // 최종 보완 2: 통합 광고 발송 판정에도 마케팅 동의 2년 만료(서버 기록 시각 기준) 적용
  var mkG = new Date(mk.grantedAt || ''); if (isNaN(mkG.getTime())) return ceGate_('NO_GRANT_TIME', '마케팅 동의 시각 없음');
  if (t.getTime() < mkG.getTime()) return ceGate_('INVALID_TIME', '마케팅 동의 시각 이전');
  if (t.getTime() >= ceAddYearsKst_(mkG, M.marketingMaxYears).getTime()) return ceGate_('CONSENT_EXPIRED', '마케팅 동의 최대 2년 만료');
  if (mk.reconfirmDueAt && t.getTime() >= new Date(mk.reconfirmDueAt).getTime()) return ceGate_('RECONFIRM_DUE', '2년 수신동의 확인 기한 도과');
  var ad = r.adReceiptConsent || {};
  if (ad.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || ad.decision !== 'GRANTED') return ceGate_('AD_RECEIPT_CONSENT_MISSING', '광고 수신 동의 없음');
  if (ad.withdrawnAt) return ceGate_('AD_RECEIPT_WITHDRAWN', '광고 수신 동의 철회');
  ev = ceEvidenceGate_(ad); if (ev) return ev;
  if (!(ad.products instanceof Array) || !ad.products.length) return ceGate_('PRODUCT_CONSENT_LIST_MISSING', '동의한 상품 목록 비어 있음 — 발송 차단');
  if (!(ad.channels instanceof Array) || !ad.channels.length) return ceGate_('CHANNEL_CONSENT_LIST_MISSING', '동의한 채널 목록 비어 있음 — 발송 차단');
  if (ad.products.indexOf(r.product) < 0) return ceGate_('PRODUCT_NOT_CONSENTED', '해당 상품 수신 동의 없음');
  if (ad.channels.indexOf(r.channel) < 0) return ceGate_('CHANNEL_NOT_CONSENTED', '해당 채널 수신 동의 없음');
  var adG = new Date(ad.grantedAt || ''); if (isNaN(adG.getTime())) return ceGate_('NO_GRANT_TIME', '광고 수신 동의 시각 없음');
  if (t.getTime() < adG.getTime()) return ceGate_('INVALID_TIME', '광고 수신 동의 시각 이전');
  if (t.getTime() >= ceAddYearsKst_(adG, M.marketingMaxYears).getTime()) return ceGate_('CONSENT_EXPIRED', '광고 수신 동의 최대 2년 만료');
  if (ad.reconfirmDueAt && t.getTime() >= new Date(ad.reconfirmDueAt).getTime()) return ceGate_('RECONFIRM_DUE', '2년 수신동의 확인 기한 도과');
  if (r.sourceBusinessId && r.sourceBusinessId !== r.businessId) {
    var cs = ceCanCrossShare_(r.sourceBusinessId + '>' + r.businessId, r.crossShareConsent || {}, t);
    if (!cs.allowed) return ceGate_(cs.code, '교차 제공 동의 검증 실패: ' + cs.reason);
  } else if (r.crossSharedConsentRequired === true && !r.crossShareConsent) return ceGate_('CROSS_SHARE_CONSENT_REQUIRED', '교차 제공 동의 필요');
  var hr = ceKstHour_(t);
  if (hr >= CE_RULES.quietHours.startHour || hr < CE_RULES.quietHours.endHour) return ceGate_('QUIET_HOURS', '21시~08시 발송 차단');
  return { allowed: true, code: 'OK', reason: '' };
}
function ceGuardMobileSales_(p) {
  p = p || {};
  var mobile = CE_RULES.services.MOBILE || {};
  var wants = /휴대폰|알뜰폰/.test(String(p.interest || '')) || p.product === 'MOBILE' || p.serviceCode === 'MOBILE' ||
    p.pageId === 'mobile' || p.pageId === 'landing-mobile';
  if (wants && !(mobile.public === true && mobile.intake === true && mobile.marketing === true)) {
    return { ok: false, code: 'MOBILE_SALES_DISABLED', message: '휴대폰 판매·접수·공개는 사전승낙서 발급 및 재개 승인 전까지 차단됩니다.' };
  }
  return null;
}
function ceEvaluateRetention_(r, now) {
  var t = (now instanceof Date) ? now : ceServerNow_(), R = CE_RULES.retention, r = r || {};
  if (r.withdrawnAt) {
    var w = new Date(r.withdrawnAt);
    return { state: 'WITHDRAWN_DISPOSE_IMMEDIATE', action: 'DISPOSE_IMMEDIATELY', deletionDue: ceKstIso_(w), noticeDue: ceKstIso_(new Date(w.getTime() + R.withdrawalNoticeDays * 86400000)) };
  }
  if (r.retentionClass === 'MARKETING_MAX_2Y') {
    var g = new Date(r.grantedAt || '');
    var expiry = ceAddYearsKst_(g, R.marketingMaxYears);
    return { state: t.getTime() >= expiry.getTime() ? 'EXPIRED_DISPOSE' : 'ACTIVE', action: t.getTime() >= expiry.getTime() ? 'DISPOSE' : null, deletionDue: ceKstIso_(expiry) };
  }
  if (r.closedAt) {
    var closed = new Date(r.closedAt); var due = new Date(closed.getTime() + R.consultationDays * 86400000);
    return { state: t.getTime() >= due.getTime() ? 'CONSULT_90D_EXPIRED_DISPOSE' : 'CONSULT_OPEN_OR_WITHIN_90D', action: t.getTime() >= due.getTime() ? 'DISPOSE' : null, deletionDue: ceKstIso_(due) };
  }
  if (r.lastResponseRequestAt) {
    var lr = new Date(r.lastResponseRequestAt); var closeAt = new Date(lr.getTime() + R.noResponseCloseDays * 86400000);
    if (t.getTime() >= closeAt.getTime()) {
      var d2 = new Date(closeAt.getTime() + R.consultationDays * 86400000);
      return { state: t.getTime() >= d2.getTime() ? 'NO_RESPONSE_CLOSED_90D_EXPIRED_DISPOSE' : 'NO_RESPONSE_30D_CLOSED_DISPOSAL_PENDING', action: t.getTime() >= d2.getTime() ? 'DISPOSE' : 'CLOSE_AND_SCHEDULE_DISPOSE', deletionDue: ceKstIso_(d2) };
    }
    return { state: 'ACTIVE_WITHIN_30D', action: null, closeDue: ceKstIso_(closeAt) };
  }
  return { state: 'ACTIVE', action: null };
}
