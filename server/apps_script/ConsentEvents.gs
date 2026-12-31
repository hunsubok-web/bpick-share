/**
 * BPICK-PLATFORM-LEGAL-20261231 — Apps Script CONSENT_EVENTS 동의 이력 원장 후보 코드 (미배포)
 * ============================================================================================
 * ■ 상태: 후보 코드(CANDIDATE) — 운영 Apps Script 프로젝트에 붙여넣지 않았고 배포하지 않았다.
 *   실제 운영 시트/운영 DB/운영 배포는 절대 금지(이번 작업 범위 밖). 검증은
 *   server/consent_events_server.py (동일 로직 격리 시뮬레이터) 로만 수행했다.
 * ■ 배포 전 필요한 것: ScriptProperties.CONSENT_EVENTS_SHEET_ID (= 테스트용 별도 시트 ID),
 *   ScriptProperties.CONSENT_EVENTS_TOKEN (호출 토큰), 시트 "CONSENT_EVENTS" 헤더(아래 COLUMNS).
 * ■ 설계 요약 (P0 1~4):
 *   - 시트에는 appendRow 만 한다(수정·삭제 함수 없음) + prevHash/recordHash 해시 체인.
 *   - serverTimestamp 는 서버 시각(new Date())으로만 기록하고 클라이언트 값을 신뢰하지 않는다.
 *   - intakeId 는 서버가 발급(IN-YYYYMMDD-XXXXXX), idempotencyKey 로 중복 접수 방지(같은 키+같은 내용 → 기존 결과 반환).
 *   - 동의 문서 버전·원문 해시(FNV-1a, UTF-16)를 서버 레지스트리와 대조하고 기록한다.
 *   - 저장 실패·read-back 불일치·예외 시 {ok:false, code:'STORAGE_WRITE_FAILED'} 로 fail-closed.
 *   - 철회는 WITHDRAWN 이벤트를 append(priorEventId 연결).
 *   - 광고 게이트: 조용시간 21~08시(KST) 차단, 빈 상품/채널 목록·증빙 누락 차단, 광고 발송 통합 검증,
 *     교차마케팅 조합별 게이트, 휴대폰 판매·접수 차단(MOBILE_SALES_DISABLED).
 *   - 보유기간: 상담 종료 후 90일 / 무응답 30일 종결 / 마케팅 최대 2년 / 철회 즉시 파기·14일 통지.
 * ============================================================================================
 */

var CE_COLLECTION = 'CONSENT_EVENTS';
var CE_COLUMNS = [
  'ledgerSeq', 'eventId', 'intakeId', 'subjectRef', 'businessId', 'recipientId', 'pageId',
  'purposeCode', 'legalBasisCode', 'documentType', 'documentVersion', 'displayedTextHash',
  'documentTextSha256', 'decision', 'channel', 'method', 'evidenceRef', 'actorRole', 'priorEventId',
  'retentionClass', 'approvalStatus', 'idempotencyKey', 'intakePayloadHash',
  'clientTimestampUtc', 'clientTimestampKst', 'serverTimestampUtc', 'serverTimestampKst', 'recordedAt',
  'prevHash', 'recordHash'
];
var CE_GENESIS = 'GENESIS';
var CE_KST_OFFSET_MS = 9 * 3600 * 1000;
var CE_RULES = {
  consentVersion: 'V1.2',
  approvalStatus: 'DRAFT_TEST_ONLY',
  metaApprovalStatus: 'DRAFT_TEST_ONLY',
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
    { id: 'RENTAL>MOBILE', transferType: 'THIRD_PARTY_PROVISION', fromBusinessId: 'RENTAL', toBusinessId: 'TELECOM', fromProduct: 'COWAY_RENTAL', toProduct: 'MOBILE', approved: false }
  ]
  /* 레지스트리(동의 문서 원문 해시·사업자·페이지)는 시트 ScriptProperties.CONSENT_DOCUMENTS_JSON 에서 읽는다. */
};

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

/* ------------------------------ 원장 append (fail-closed) ------------------------------ */
function ceAppendRecords_(rows) {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(30000)) throw ceErr_('LOCK_TIMEOUT', '원장 잠금 대기 시간 초과', 503);
  try {
    var sh = ceSheet_();
    var lastRow = sh.getLastRow();
    var prevHash = CE_GENESIS, seq = 0;
    if (lastRow >= 2) {
      var lastVals = sh.getRange(lastRow, 1, 1, CE_COLUMNS.length).getValues()[0];
      seq = Number(lastVals[0]) || (lastRow - 1);
      prevHash = String(lastVals[CE_COLUMNS.length - 1] || CE_GENESIS);
    }
    var out = [];
    rows.forEach(function (r) {
      seq += 1;
      var rec = {}; CE_COLUMNS.forEach(function (c) { rec[c] = r[c] === undefined ? '' : r[c]; });
      rec.ledgerSeq = seq; rec.prevHash = prevHash;
      var withoutHash = {}; CE_COLUMNS.forEach(function (c) { if (c !== 'recordHash') withoutHash[c] = rec[c]; });
      rec.recordHash = ceSha256_(ceCanonical_(withoutHash));
      var arr = CE_COLUMNS.map(function (c) { return rec[c]; });
      sh.appendRow(arr);
      // read-back 검증: 마지막 줄의 recordHash 가 일치해야 성공
      var verifyRow = sh.getLastRow();
      var back = sh.getRange(verifyRow, 1, 1, CE_COLUMNS.length).getValues()[0];
      if (String(back[CE_COLUMNS.length - 1]) !== rec.recordHash || Number(back[0]) !== seq) {
        throw ceErr_('STORAGE_WRITE_FAILED', 'read-back 검증 실패(fail-closed)', 503);
      }
      prevHash = rec.recordHash; out.push(rec);
    });
    return out;
  } catch (e) {
    if (e.code) throw e;
    throw ceErr_('STORAGE_WRITE_FAILED', '저장 실패 — 성공으로 처리하지 않음(fail-closed): ' + e.message, 503);
  } finally {
    try { lock.releaseLock(); } catch (e2) {}
  }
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
  var now = meta.now;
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
    clientTimestampUtc: (ev.clientTimestamp && ev.clientTimestamp.utc) || '', clientTimestampKst: (ev.clientTimestamp && ev.clientTimestamp.kst) || '',
    serverTimestampUtc: ceUtcIso_(now), serverTimestampKst: ceKstIso_(now), recordedAt: ceKstIso_(now)
  };
}

/* ------------------------------ API 진입점 ------------------------------ */
function doPost(e) {
  try {
    var body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    var token = ceProps_().getProperty('CONSENT_EVENTS_TOKEN');
    if (!token || body.token !== token) return ceJson_({ ok: false, code: 'UNAUTHORIZED', message: '호출 토큰 불일치' }, 401);
    var action = body.action;
    if (action === 'intake') return ceJson_(ceIntake_(body.intake || {}, body.now));
    if (action === 'consentEvent') return ceJson_(ceAppendSingle_(body.event || body, body.now));
    if (action === 'withdraw') return ceJson_(ceWithdraw_(body));
    if (action === 'gateAd') return ceJson_(ceCanSendAds_(body.record || {}, body.now));
    if (action === 'gateMarketingMessage') return ceJson_(ceCanSendMarketingMessage_(body.request || {}, body.now));
    if (action === 'gateCrossShare') return ceJson_(ceCanCrossShare_(body.comboId, body.record || {}, body.now));
    if (action === 'gateMobileSales') return ceJson_(ceGuardMobileSales_(body.payload || {}) || { ok: true });
    if (action === 'retentionEvaluate') return ceJson_({ ok: true, result: ceEvaluateRetention_(body.record || {}, body.now) });
    return ceJson_({ ok: false, code: 'UNKNOWN_ACTION' }, 400);
  } catch (err) {
    return ceJson_({ ok: false, code: err.code || 'INTERNAL_ERROR_FAIL_CLOSED', message: err.message }, err.status || 500);
  }
}
function ceJson_(obj, status) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}

function ceAppendSingle_(ev, nowIso) {
  var now = nowIso ? new Date(nowIso) : new Date(); // 서버 시각만 사용(클라이언트 serverTimestamp 무시)
  var doc = ceValidateEvent_(ev);
  var rec = ceBuildRow_(ev, doc, { now: now });
  return { ok: true, record: ceAppendRecords_([rec])[0] };
}

function ceWithdraw_(body) {
  var prior = ceFindRowByEventId_(body.priorEventId || '');
  if (!prior) throw ceErr_('PRIOR_EVENT_NOT_FOUND', '철회 대상 이전 이벤트 없음', 404);
  if (prior.decision === 'WITHDRAWN') throw ceErr_('ALREADY_WITHDRAWN', '이미 철회된 이벤트', 409);
  var doc = ceDocs_()[prior.documentType];
  var ev = {
    eventId: body.eventId || ('evt_wd_' + Math.random().toString(36).slice(2, 10)),
    documentType: prior.documentType, documentVersion: prior.documentVersion, purposeCode: prior.purposeCode,
    displayedTextHash: doc.fnv1a, decision: 'WITHDRAWN', businessId: prior.businessId, recipientId: prior.recipientId,
    pageId: body.pageId || prior.pageId, evidenceRef: body.evidenceRef || 'WITHDRAW_REQUEST',
    priorEventId: prior.eventId, method: body.method || 'WEB', clientTimestamp: body.clientTimestamp
  };
  var now = body.now ? new Date(body.now) : new Date();
  var rec = ceBuildRow_(ev, doc, { now: now, subjectRef: prior.subjectRef, intakeId: prior.intakeId });
  return { ok: true, record: ceAppendRecords_([rec])[0] };
}

function ceIntake_(p, nowIso) {
  var idem = p.idempotencyKey || p.requestId;
  if (!idem) throw ceErr_('IDEMPOTENCY_KEY_REQUIRED', 'idempotencyKey(또는 requestId) 필요', 400);
  var payloadHash = ceSha256_(JSON.stringify([p.name, p.phone, p.interest, p.detail, p.businessId, p.pageId, p.consentVersion, p.consents || {}, (p.consentEvents || []).map(function (e) { return e.documentType; })]));
  var existing = ceFindRowByIdempotency_(idem);
  if (existing) {
    if (String(existing.intakePayloadHash) === payloadHash) return { ok: true, dedupe: true, intakeId: existing.intakeId };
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
  var now = nowIso ? new Date(nowIso) : new Date(); // 서버 시각 부여
  var intakeId = 'IN-' + (new Date(now.getTime() + CE_KST_OFFSET_MS)).toISOString().slice(0, 10).replace(/-/g, '') + '-' + Math.random().toString(36).slice(2, 8).toUpperCase();
  var subjectRef = 'sub_' + ceSha256_('bpick-test-salt:' + String(p.phone || '')).slice(0, 16);
  var rows = events.map(function (e) {
    var doc = ceValidateEvent_(e);
    return ceBuildRow_(e, doc, { now: now, intakeId: intakeId, subjectRef: subjectRef, idempotencyKey: idem, payloadHash: payloadHash, pageId: p.pageId });
  });
  var built = ceAppendRecords_(rows);
  return { ok: true, dedupe: false, intakeId: intakeId, events: built.length, subjectRef: subjectRef };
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
function ceCanSendAds_(r, nowIso) {
  var M = CE_RULES.marketing, t = new Date(nowIso || Date.now());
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
function ceCanCrossShare_(comboId, r, nowIso) {
  var M = CE_RULES.marketing, t = new Date(nowIso || Date.now()), combo = ceFindCombo_(comboId), r = r || {};
  if (!combo) return ceGate_('UNKNOWN_COMBINATION', '알 수 없는 조합');
  if (r.withdrawnAt) return ceGate_('WITHDRAWN', '교차마케팅 동의 철회 — 즉시 차단');
  var toSvc = CE_RULES.services[combo.toProduct];
  if (!toSvc || toSvc.public !== true) return ceGate_('TARGET_PRODUCT_BLOCKED', '대상 상품 판매·공개 승인 전 차단');
  var fromSvc = CE_RULES.services[combo.fromProduct];
  if (!fromSvc || fromSvc.businessId !== combo.fromBusinessId) return ceGate_('INVALID_COMBINATION', '조합 정의 오류');
  if (fromSvc.public !== true) return ceGate_('SOURCE_PRODUCT_BLOCKED', '송신 상품이 공개·승인 전');
  if (combo.transferType === 'THIRD_PARTY_PROVISION') { if (M.crossShareEnabled !== true) return ceGate_('CROSS_SHARE_DISABLED', '교차 공유 비활성'); }
  else if (M.crossProductEnabled !== true) return ceGate_('CROSS_PRODUCT_DISABLED', '상품 간 교차마케팅 비활성');
  if (r.decision !== 'GRANTED') return ceGate_('NO_CROSS_SHARE_CONSENT', '교차마케팅 별도 동의 없음');
  if (combo.approved !== true || M.approvedCombinations.indexOf(combo.id) < 0) return ceGate_('COMBINATION_NOT_APPROVED', '조합 미승인');
  if (CE_RULES.approvalStatus !== 'APPROVED' || CE_RULES.metaApprovalStatus !== 'APPROVED') return ceGate_('VERSION_NOT_APPROVED', '동의 문구 미승인');
  var ev = ceEvidenceGate_(r); if (ev) return ev;
  var g = new Date(r.grantedAt || ''); if (isNaN(g.getTime())) return ceGate_('NO_GRANT_TIME', '유효한 동의 시각 없음');
  if (t.getTime() >= ceAddYearsKst_(g, M.marketingMaxYears).getTime()) return ceGate_('CONSENT_EXPIRED', '교차마케팅 동의 최대 2년 만료');
  return { allowed: true, code: 'OK', reason: '' };
}
function ceCanSendMarketingMessage_(req, nowIso) {
  var M = CE_RULES.marketing, r = req || {}, t = new Date(nowIso || Date.now());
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
  var ad = r.adReceiptConsent || {};
  if (ad.documentType !== 'PRIVACY_CONSENT_AD_RECEIPT' || ad.decision !== 'GRANTED') return ceGate_('AD_RECEIPT_CONSENT_MISSING', '광고 수신 동의 없음');
  if (ad.withdrawnAt) return ceGate_('AD_RECEIPT_WITHDRAWN', '광고 수신 동의 철회');
  ev = ceEvidenceGate_(ad); if (ev) return ev;
  if (!(ad.products instanceof Array) || !ad.products.length) return ceGate_('PRODUCT_CONSENT_LIST_MISSING', '동의한 상품 목록 비어 있음 — 발송 차단');
  if (!(ad.channels instanceof Array) || !ad.channels.length) return ceGate_('CHANNEL_CONSENT_LIST_MISSING', '동의한 채널 목록 비어 있음 — 발송 차단');
  if (ad.products.indexOf(r.product) < 0) return ceGate_('PRODUCT_NOT_CONSENTED', '해당 상품 수신 동의 없음');
  if (ad.channels.indexOf(r.channel) < 0) return ceGate_('CHANNEL_NOT_CONSENTED', '해당 채널 수신 동의 없음');
  if (r.sourceBusinessId && r.sourceBusinessId !== r.businessId) {
    var cs = ceCanCrossShare_(r.sourceBusinessId + '>' + r.businessId, r.crossShareConsent || {}, nowIso);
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
function ceEvaluateRetention_(r, nowIso) {
  var t = new Date(nowIso || Date.now()), R = CE_RULES.retention, r = r || {};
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
