#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BPICK-PLATFORM-LEGAL-20261231 — CONSENT_EVENTS 서버(격리 테스트)용 레지스트리 내보내기
=====================================================================
· 단일 소스 assets/bpick-config.js + bpick-consent.js 에서 서버가 대조할 값만 뽑아
  server/consent_registry.json 으로 저장한다 (동의 원문 canonicalText · FNV-1a 해시 ·
  버전 · 보유기간 · 조용시간 · 채널/승인 상태 · 교차마케팅 조합 · 사업자 · 페이지).
· 운영 Apps Script/운영 시트와는 무관한 테스트 사본 전용이다.
"""
import hashlib
import json
import sys
from pathlib import Path

import quickjs

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "server" / "consent_registry.json"

JS_BUILD = r"""
(function () {
  var C = BPickConfig;
  var K = C.CONSENT;
  var M = C.MARKETING;
  var fnv = BPickConsent._util.fnv1a;
  function doc(documentType, purposeCode, title, parts) {
    var text = [title].concat(parts).join(' | ');
    return { documentType: documentType, purposeCode: purposeCode, version: K.version, title: title, canonicalText: text, fnv1a: fnv(text) };
  }
  var cs = K.optional.crossShare;
  var csParts = [cs.text, '철회: ' + cs.withdraw.method + ' ' + cs.withdraw.effect];
  (cs.combinations || []).forEach(function (c) {
    csParts.push(c.id + ': 대상 ' + c.toBusinessName + ' / 목적 ' + c.purpose + ' / 항목 ' + (c.items || []).join(', ') + ' / 보유기간 ' + c.retention);
  });
  var docs = [];
  docs.push(doc(K.required.documentType, K.required.purposeCode, K.required.title,
    ['목적: ' + K.required.purpose, '항목: ' + K.required.items, '보유·이용기간: ' + K.required.retention]));
  docs.push(doc(K.optional.marketingPrivacy.documentType, K.optional.marketingPrivacy.purposeCode, K.optional.marketingPrivacy.title,
    [K.optional.marketingPrivacy.text, '보유·이용기간: ' + K.optional.marketingPrivacy.retention]));
  docs.push(doc(K.optional.adReceipt.documentType, K.optional.adReceipt.purposeCode, K.optional.adReceipt.title,
    [K.optional.adReceipt.text]));
  docs.push(doc(cs.documentType, cs.purposeCode, cs.title, csParts));
  var pages = {};
  C.PAGES.forEach(function (p) {
    pages[p.pageId] = { pageId: p.pageId, route: p.route, canIntake: !!p.canIntake, businessIds: p.businessIds || [],
      serviceTypes: p.serviceTypes || [], footerType: p.footerType || null, salesDisabled: !!p.salesDisabled };
  });
  var businesses = {};
  Object.keys(C.BUSINESSES).forEach(function (id) {
    var b = C.BUSINESSES[id];
    businesses[id] = { businessId: id, legalName: b.legalName, intakeOptions: b.intakeOptions || [], phone: b.phone };
  });
  var services = {};
  Object.keys(C.SERVICES).forEach(function (code) {
    var s = C.SERVICES[code];
    services[code] = { code: code, businessId: s.businessId, public: !!s.public, intake: !!s.intake, marketing: !!s.marketing };
  });
  var combos = (cs.combinations || []).map(function (c) {
    return { id: c.id, transferType: c.transferType, fromBusinessId: c.fromBusinessId, toBusinessId: c.toBusinessId,
      fromProduct: c.fromProduct, toProduct: c.toProduct, purposeCode: c.purposeCode, purpose: c.purpose,
      items: c.items, retention: c.retention, approved: !!c.approved };
  });
  var channels = {};
  Object.keys(M.channels).forEach(function (k) {
    var ch = M.channels[k];
    channels[k] = { enabled: !!ch.enabled, freeOptOut: ch.freeOptOut || null, senderApproved: !!ch.senderApproved };
  });
  return JSON.stringify({
    generatedFrom: { config: 'assets/bpick-config.js', consent: 'assets/bpick-consent.js', schemaVersion: C.META.schemaVersion },
    consentVersion: K.version,
    approvalStatus: K.approvalStatus,
    metaApprovalStatus: C.META.approvalStatus,
    effectiveAt: K.effectiveAt,
    retention: {
      consultationDays: K.retention.consultationDays,
      noResponseCloseDays: K.retention.noResponseCloseDays,
      marketingMaxYears: K.retention.marketingMaxYears,
      reconfirmYears: K.retention.reconfirmYears,
      withdrawalNoticeDays: K.retention.withdrawalNoticeDays
    },
    quietHours: M.quietHours,
    marketing: {
      adSendEnabled: !!M.adSendEnabled,
      crossShareEnabled: !!M.crossShareEnabled,
      crossProductEnabled: !!M.crossProductEnabled,
      approvedCombinations: M.approvedCombinations || [],
      existingCustomerEnrollEnabled: !!M.existingCustomerEnrollEnabled,
      marketingMaxYears: M.marketingMaxYears,
      reconfirmYears: M.reconfirmYears,
      notificationDueDays: M.notificationDueDays,
      channels: channels,
      allowedProducts: M.allowedProducts || []
    },
    services: services,
    businesses: businesses,
    pages: pages,
    combinations: combos,
    documents: docs
  });
})()
"""


def build_registry():
    ctx = quickjs.Context()
    ctx.eval((ROOT / "assets/bpick-config.js").read_text(encoding="utf-8"))
    ctx.eval((ROOT / "assets/bpick-consent.js").read_text(encoding="utf-8"))
    reg = json.loads(ctx.eval(JS_BUILD))
    for d in reg["documents"]:
        d["sha256"] = hashlib.sha256(d["canonicalText"].encode("utf-8")).hexdigest()
    reg["documentIndex"] = {d["documentType"]: d for d in reg["documents"]}
    del reg["documents"]
    return reg


def write_registry(path=OUT, registry=None):
    reg = registry or build_registry()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(reg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    p = write_registry(out)
    print("wrote", p)
