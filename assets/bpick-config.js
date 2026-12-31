/* =====================================================================
   B픽 PLATFORM 공통 운영 표준 V1.2 — 공통 설정값 단일 소스 (PUBLIC_CONFIG / PAGE_REGISTRY / LEGAL_VERSION)
   업무 ID: BPICK-PLATFORM-LEGAL-20261231 · 개발 검증용(승인 전 초안)
   ---------------------------------------------------------------------
   · 이 파일 한 곳만 수정하면 푸터 3종(INTEGRATED/RENTAL/TELECOM), 정책 화면, 상담 CTA,
     상담 동의 UI, 견적·상담 화면의 사업자 정보가 같은 값으로 반영됩니다.
   · 정적 페이지의 푸터·정책 화면 HTML은 `tools/build_platform.py` 가 이 파일과
     bpick-footer.js / bpick-consent.js 를 읽어 정적 문자열로 생성해 각 페이지에 삽입합니다.
   · 미확정 법정 필드(민원처리 주소·호스팅 제공자 상호·공정위 사업자정보확인 링크 등)는
     추정하지 않고 null 로 두며, 화면 표시는 테스트용으로만 "확인 필요" 로 렌더링합니다.
   · 기존 운영 원본·배포와 분리된 로컬 브랜치(feat/platform-legal-v12) 전용입니다.
   ===================================================================== */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.BPickConfig = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  /* ---------- 버전 ---------- */
  var META = {
    workId: 'BPICK-PLATFORM-LEGAL-20261231',
    schemaVersion: '1.2.0',
    configVersion: '2026-12-31.V1.2',
    legalVersion: 'V1.2',
    approvalStatus: 'APPROVED',
    approvalStatusKo: '대표 승인 완료 · 운영 배포',
    sourceDocId: '1heOr8EQeGqim5a_UB4NgfsycyHhEEsdcLvmv2_XRzvc',
    sourceDocTitle: 'B픽 PLATFORM 공통 운영 표준 V1.2 구축 설계안 [운영 기준 확정·개발 검증용]',
    siteOrigin: 'https://bpickmall.co.kr',
    builtAt: '2026-12-31'
  };

  /* ---------- 공통 값 (사업자 공통 · 한 번만 표시) ---------- */
  var COMMON = {
    brand: 'BPICK',
    brandKo: 'B픽몰',
    commonEmail: 'bpick88s@gmail.com',
    privacyOfficer: '복헌수',
    supportHours: '평일 09:00~18:00 (KST)',
    onlineIntakeHours: '온라인 문의 24시간 접수 (승인·가동 후)',
    weekendReplyPolicy: '주말·공휴일 문의 접수 가능 · 상담 가능 시 순차 회신 (고정 상담시간 미확정 · 실시간 응답 보장 아님)',
    /* 호스팅서비스 제공자(전자상거래법 시행령 제11조의4 표시사항): 실제 계약 주체 확인 전이므로 null.
       GitHub Pages 후보값은 확인 전이며 공개 확정값이 아니다. */
    hostingProvider: 'GitHub, Inc.',
    hostingProviderCandidate: 'GitHub, Inc.',
    hostingProviderStatus: '대표 확정 (2026-12-31) — 호스팅서비스 제공자: GitHub, Inc.',
    hostingProviderNote: 'Apps Script 등 별도 호스팅 화면은 실제 제공자 법정 상호를 확인해 독립 설정해야 합니다.',
    copyrightTemplate: 'Copyright © {year} BPICK. All rights reserved.',
    /* 공통 링크(정책 6종) — 실제 페이지(policy/)와 1:1 연결 */
    policyLinks: [
      { key: 'terms', label: '이용약관', path: 'policy/terms.html' },
      { key: 'privacy', label: '개인정보처리방침', path: 'policy/privacy.html', emphasize: true },
      { key: 'contractGuide', label: '가입 및 계약 안내', path: 'policy/contract-guide.html' },
      { key: 'subsidyRefund', label: '가입지원금 및 반환 안내', path: 'policy/subsidy-refund.html' },
      { key: 'supportFaq', label: '고객지원 및 FAQ', path: 'policy/support-faq.html' },
      { key: 'businessInfo', label: '사업자정보확인', path: 'policy/business-info.html' }
    ]
  };

  /* ---------- 사업자별 공개 설정 (V1.2 §03 등록증 확인값) ---------- */
  var BUSINESSES = {
    RENTAL: {
      businessId: 'RENTAL',
      serviceType: 'COWAY_RENTAL',
      footerType: 'RENTAL',
      legalName: '코웨이 B픽 대리점',
      repName: '복헌수',
      registrationNo: '579-10-03157',
      mailOrderNo: '제2026-충남 천안-0198호',
      medicalDeviceNo: '제2026-4490260-00002호',
      displayRegion: '충청남도 천안시 동남구',
      fullAddress: '충청남도 천안시 동남구 청수5로 3, 9층 904.905호 R106호(청당동, 랜드마크원)',
      complaintAddress: '충청남도 천안시 동남구 청수5로 3, 9층 904.905호 R106호(청당동, 랜드마크원)', /* 민원처리 주소: 사업장 소재지와 동일 (2026-12-31 대표 확정) */
      phone: '010-8817-2515',
      phoneNote: '대표 확정 · 실제 연결 검수 예정',
      email: 'bpick88s@gmail.com',
      kakaoUrl: 'https://pf.kakao.com/_rxaiYn',
      kakaoLabel: '코웨이 B픽 대리점 카카오톡 상담',
      businessVerifyUrl: 'https://www.ftc.go.kr/bizCommPop.do?wrkr_no=5791003157', /* 공정위 사업자정보확인: 사업자등록번호 579-10-03157 숫자만 (2026-12-31 대표 확정) */
      preApprovalUrl: null,
      products: ['COWAY_RENTAL'],
      marketingProductLabel: '코웨이 렌탈',
      intakeOptions: ['정수기', '얼음정수기', '공기청정기', '비데', '매트리스', '잘 모르겠어요 — 추천 상담'],
      businessInfoAnchor: 'rental'
    },
    TELECOM: {
      businessId: 'TELECOM',
      serviceType: 'TELECOM_INTERNET',
      footerType: 'TELECOM',
      legalName: '다쏜다 B픽통신점',
      repName: '복헌수',
      registrationNo: '252-37-01682',
      mailOrderNo: '제2026-충남천안-1723호',
      medicalDeviceNo: null, /* 의료기기 판매업 신고번호: 렌탈(코웨이)만 해당 */
      displayRegion: '충청남도 천안시 동남구',
      fullAddress: '충청남도 천안시 동남구 청수5로 3, 9층 904.905-R301호(청당동, 랜드마크원)',
      complaintAddress: '충청남도 천안시 동남구 청수5로 3, 9층 904.905-R301호(청당동, 랜드마크원)', /* 민원처리 주소: 사업장 소재지와 동일 (2026-12-31 대표 확정) */
      phone: '010-6442-2516',
      phoneNote: '2026.12.31 대표 확정 · 실제 연결 검수 예정',
      email: 'bpick88s@gmail.com',
      kakaoUrl: 'https://pf.kakao.com/_TxfqQn',
      kakaoLabel: '다쏜다 B픽통신점 카카오톡 상담',
      businessVerifyUrl: 'https://www.ftc.go.kr/bizCommPop.do?wrkr_no=2523701682', /* 공정위 사업자정보확인: 252-37-01682 (2026-12-31 대표 확정) */
      preApprovalUrl: null, /* 온라인 판매점 사전승낙 확인 링크: 유효성·표시대상 확인 후 해당 시만 표시 (휴대폰 활성화 시 필수) */
      preApprovalDocument: null, /* 휴대폰 사전승낙서 발급·확인 정보(발급번호·확인일 등): 미확정 — 휴대폰 활성화 시 필수 */
      preApprovalConfirmed: false, /* 휴대폰 사전승낙서 발급·유효성 대조 완료 여부: 미확인 — 휴대폰 활성화 시 true 필수 */
      products: ['TELECOM_INTERNET'],
      marketingProductLabel: '인터넷·IPTV',
      intakeOptions: ['인터넷·TV', '인터넷 단독', 'TV만', '소호(사업자)', '아직 비교 중이에요'],
      businessInfoAnchor: 'telecom'
    }
  };

  /* ---------- 서비스·마케팅 활성화 플래그 (대표 결정 2026.12.31) ---------- */
  var SERVICES = {
    COWAY_RENTAL: {
      code: 'COWAY_RENTAL', label: '코웨이 렌탈', businessId: 'RENTAL',
      public: true, intake: true, marketing: true, canSendSms: false, canSendKakao: false,
      status: '공개 후보 허용', note: 'V1.2 공개 후보(코웨이 렌탈·인터넷·IPTV만 허용)'
    },
    TELECOM_INTERNET: {
      code: 'TELECOM_INTERNET', label: '인터넷·IPTV', businessId: 'TELECOM',
      public: true, intake: true, marketing: true, canSendSms: false, canSendKakao: false,
      status: '공개 후보 허용', note: 'V1.2 공개 후보(코웨이 렌탈·인터넷·IPTV만 허용)'
    },
    MOBILE: {
      code: 'MOBILE', label: '휴대폰', businessId: 'TELECOM',
      public: false, intake: false, marketing: false, canSendSms: false, canSendKakao: false,
      status: '보류/차단',
      note: '사전승낙서 발급·재개 승인 전까지 공개 경로·통합 상품 탭·sitemap·링크·서버 접수·직접 URL·광고 발신 큐 차단. MOBILE 상품코드만 내부 예약.'
    },
    GROUP_BUY: {
      code: 'GROUP_BUY', label: '공동구매', businessId: null,
      public: false, intake: false, marketing: false, canSendSms: false, canSendKakao: false,
      reservedOnly: true,
      status: '확장 코드만 예약',
      note: '내부 예약 코드로만 존재. 공개 화면·동의 선택·광고·API·직접 URL 노출 차단.'
    },
    COMPREHENSIVE_RENTAL: {
      code: 'COMPREHENSIVE_RENTAL', label: '종합렌탈', businessId: null,
      public: false, intake: false, marketing: false, canSendSms: false, canSendKakao: false,
      excluded: true, inScope: false,
      status: '범위 제외',
      note: '이번 V1.2 개발·공개·접수·교차마케팅 대상에서 제외. 기존 자료 보존, 별도 재개 승인 전 신규 노출·접수 금지.'
    }
  };

  /* ---------- 마케팅·광고 발송 게이트 (전부 비활성) ---------- */
  var MARKETING = {
    adSendEnabled: false,          /* 실제 광고 발송: 요건 검증 + 대표 별도 승인 전 모두 비활성 */
    crossShareEnabled: false,      /* 교차 사업자 이용·공유(제3자 제공 수준): 실제 처리관계 확인 전 차단 */
    crossProductEnabled: false,    /* 동일 사업자 내 상품 간 교차마케팅(통신 인터넷↔휴대폰 등): 승인 전 차단 */
    approvedCombinations: [],      /* 조합별 처리관계·계약 승인 목록(예: 'RENTAL>TELECOM'). 승인 전 빈 배열 → 전부 차단 */
    existingCustomerEnrollEnabled: false, /* 기존 고객 미입증 편입 차단 */
    quietHours: { startHour: 21, endHour: 8, timezone: 'Asia/Seoul' }, /* 21~08시 발송 차단(내부 기준) */
    notificationDueDays: 14,       /* 동의·거부·철회 처리 결과 14일 이내 통지 */
    reconfirmYears: 2,             /* 2년마다 수신동의 여부 확인 */
    marketingMaxYears: 2,          /* 마케팅 유효 동의일부터 최대 2년 */
    channels: {
      SMS: {
        code: 'SMS', label: '문자', enabled: false,
        reason: '무료 수신거부 수단(080 등) 확정·검증 전 · 발신자 표시 요건 확인 전',
        freeOptOut: null,          /* 080 번호: 확정 전 null */
        senderApproved: false
      },
      KAKAO: {
        code: 'KAKAO', label: '카카오톡', enabled: false,
        reason: '카카오 채널·발신자·수신동의 범위 확인 전',
        freeOptOut: null,
        senderApproved: false
      }
    },
    /* 광고성 정보 수신 동의 상품 선택지: V1.2 공개 후보는 코웨이 렌탈 / 인터넷·IPTV만 */
    allowedProducts: ['COWAY_RENTAL', 'TELECOM_INTERNET']
  };

  /* ---------- 개인정보 보유기간·동의 기준 (V1.2 §06·§07·§10) ---------- */
  var CONSENT = {
    version: 'V1.2',
    approvalStatus: 'APPROVED',
    effectiveAt: '2027-01-01', /* 시행일: 2026-12-31 대표 확정 */
    required: {
      code: 'REQUIRED_PRIVACY',
      purposeCode: 'INTAKE_CONSULTATION',
      legalBasisCode: 'CONSENT',
      documentType: 'PRIVACY_CONSENT_INTAKE',
      title: '[필수] 개인정보 수집·이용 동의 (상담 단계)',
      purpose: '신청한 상품 상담, 견적 작성 및 문의 회신',
      items: '연락처, 상담 희망 상품, 성함(필요한 경우)',
      retention: '상담 종료 후 90일 (법정 보존분 별도, 목적 소멸 시 지체 없이 파기)',
      refusal: '동의를 거부할 수 있으며, 필수 정보를 제공하지 않으면 해당 온라인 상담의 진행이 어려울 수 있습니다. 선택 정보에는 동의하지 않아도 기본 상담을 이용할 수 있습니다.'
    },
    optional: {
      marketingPrivacy: {
        code: 'OPT_MARKETING_PRIVACY',
        purposeCode: 'MARKETING_PROCESSING',
        legalBasisCode: 'CONSENT',
        documentType: 'PRIVACY_CONSENT_MARKETING',
        title: '[선택 1] 마케팅용 개인정보 수집·이용 동의',
        retention: '동의일부터 최대 2년 (철회·목적 소멸 시 조기 파기)',
        text: '선택한 상품(코웨이 렌탈 / 인터넷·IPTV)의 상품·프로모션 홍보 및 판매 권유를 위해 성명(필요 시), 연락처, 기존 이용상품, 관심 상품을 동의일부터 최대 2년 동안 처리하는 것에 동의합니다. 거부할 수 있으며 상담·가입에는 불이익이 없습니다.'
      },
      adReceipt: {
        code: 'OPT_AD_RECEIPT',
        purposeCode: 'MARKETING_AD_RECEIPT',
        legalBasisCode: 'CONSENT',
        documentType: 'PRIVACY_CONSENT_AD_RECEIPT',
        title: '[선택 2] 광고성 정보 수신 동의',
        text: '확정된 실제 발신 사업자의 광고성 상품·프로모션 정보를 선택한 채널로 받는 것에 동의합니다. 상품과 채널(문자 / 카카오톡)은 각각 선택하며, 각각 미선택이 기본값입니다. 미동의는 상담·가입에 불이익이 없습니다.',
        channels: ['SMS', 'KAKAO']
      },
      crossShare: {
        code: 'OPT_CROSS_SHARE',
        purposeCode: 'CROSS_BUSINESS_SHARE',
        legalBasisCode: 'CONSENT',
        documentType: 'PRIVACY_CONSENT_CROSS_SHARE',
        title: '[선택 3] 교차마케팅(코웨이·인터넷·IPTV·휴대폰 간 이용·제공) 동의',
        optional: true,
        defaultGranted: false,
        contextScope: ['RENTAL', 'TELECOM', 'INTEGRATED'],
        recipientRental: '다쏜다 B픽통신점',
        recipientTelecom: '코웨이 B픽 대리점',
        text: '선택한 조합에 한해 송신 사업자가 수신 사업자에게 최소 항목(성명(필요 시), 연락처, 관심 상품)을 코웨이 렌탈·인터넷·IPTV·휴대폰 상품·프로모션 안내 및 상담 권유 목적으로 제공·이용하는 것에 동의합니다. 각 조합의 목적·대상 사업자·제공 항목·보유기간은 아래 표와 같이 분리되며, 동의하지 않아도 상담·가입에 불이익이 없습니다. 실제 처리관계·계약 확인 전까지 공유·이용은 실행되지 않습니다(차단).',
        withdraw: {
          anytime: true,
          method: '고객센터(010-8817-2515 · 010-6442-2516), 공통 이메일(bpick88s@gmail.com), 각 사업자 카카오톡 채널로 언제든 철회 요청 가능',
          effect: '철회 접수 시점부터 해당 조합의 교차마케팅(이용·제3자 제공·광고 발송)을 즉시 중단하고 관련 기록을 지체 없이 파기합니다. 철회는 상담·가입에 불이익이 없으며, 처리 결과는 14일 이내 통지합니다.'
        },
        items: ['성명(필요 시)', '연락처(휴대폰번호)', '관심 상품'],
        retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
        /* 조합별 동의 상태·철회 차단 게이트 단위. 모든 조합은 approved:false(기본 차단). */
        combinations: [
          {
            id: 'RENTAL>TELECOM', transferType: 'THIRD_PARTY_PROVISION',
            fromBusinessId: 'RENTAL', fromBusinessName: '코웨이 B픽 대리점', fromProduct: 'COWAY_RENTAL', fromProductLabel: '코웨이 렌탈',
            toBusinessId: 'TELECOM', toBusinessName: '다쏜다 B픽통신점', toProduct: 'TELECOM_INTERNET', toProductLabel: '인터넷·IPTV',
            purposeCode: 'CROSS_MKT_RENTAL_TO_TELECOM',
            purpose: '코웨이 렌탈을 상담한 고객에게 다쏜다 B픽통신점이 인터넷·IPTV 상품·프로모션 안내 및 상담 권유',
            items: ['성명(필요 시)', '연락처', '코웨이 렌탈 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          },
          {
            id: 'TELECOM>RENTAL', transferType: 'THIRD_PARTY_PROVISION',
            fromBusinessId: 'TELECOM', fromBusinessName: '다쏜다 B픽통신점', fromProduct: 'TELECOM_INTERNET', fromProductLabel: '인터넷·IPTV',
            toBusinessId: 'RENTAL', toBusinessName: '코웨이 B픽 대리점', toProduct: 'COWAY_RENTAL', toProductLabel: '코웨이 렌탈',
            purposeCode: 'CROSS_MKT_TELECOM_TO_RENTAL',
            purpose: '인터넷·IPTV를 상담한 고객에게 코웨이 B픽 대리점이 코웨이 렌탈 상품·프로모션 안내 및 상담 권유',
            items: ['성명(필요 시)', '연락처', '인터넷·IPTV 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          },
          {
            id: 'TELECOM>MOBILE', transferType: 'SAME_BUSINESS_CROSS_PRODUCT',
            fromBusinessId: 'TELECOM', fromBusinessName: '다쏜다 B픽통신점', fromProduct: 'TELECOM_INTERNET', fromProductLabel: '인터넷·IPTV',
            toBusinessId: 'TELECOM', toBusinessName: '다쏜다 B픽통신점', toProduct: 'MOBILE', toProductLabel: '휴대폰',
            purposeCode: 'CROSS_MKT_TELECOM_TO_MOBILE',
            purpose: '인터넷·IPTV를 상담한 고객에게 다쏜다 B픽통신점이 휴대폰 상품·프로모션 안내 (사전승낙서 발급·재개 승인 전 차단)',
            items: ['성명(필요 시)', '연락처', '인터넷·IPTV 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          },
          {
            id: 'MOBILE>TELECOM', transferType: 'SAME_BUSINESS_CROSS_PRODUCT',
            fromBusinessId: 'TELECOM', fromBusinessName: '다쏜다 B픽통신점', fromProduct: 'MOBILE', fromProductLabel: '휴대폰',
            toBusinessId: 'TELECOM', toBusinessName: '다쏜다 B픽통신점', toProduct: 'TELECOM_INTERNET', toProductLabel: '인터넷·IPTV',
            purposeCode: 'CROSS_MKT_MOBILE_TO_TELECOM',
            purpose: '휴대폰을 상담한 고객에게 다쏜다 B픽통신점이 인터넷·IPTV 상품·프로모션 안내 (휴대폰 판매·접수 재개 전 차단)',
            items: ['성명(필요 시)', '연락처', '휴대폰 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          },
          {
            id: 'RENTAL>MOBILE', transferType: 'THIRD_PARTY_PROVISION',
            fromBusinessId: 'RENTAL', fromBusinessName: '코웨이 B픽 대리점', fromProduct: 'COWAY_RENTAL', fromProductLabel: '코웨이 렌탈',
            toBusinessId: 'TELECOM', toBusinessName: '다쏜다 B픽통신점', toProduct: 'MOBILE', toProductLabel: '휴대폰',
            purposeCode: 'CROSS_MKT_RENTAL_TO_MOBILE',
            purpose: '코웨이 렌탈을 상담한 고객에게 다쏜다 B픽통신점이 휴대폰 상품·프로모션 안내 (사전승낙서 발급·재개 승인 전 차단)',
            items: ['성명(필요 시)', '연락처', '코웨이 렌탈 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          },
          {
            id: 'MOBILE>RENTAL', transferType: 'THIRD_PARTY_PROVISION',
            fromBusinessId: 'TELECOM', fromBusinessName: '다쏜다 B픽통신점', fromProduct: 'MOBILE', fromProductLabel: '휴대폰',
            toBusinessId: 'RENTAL', toBusinessName: '코웨이 B픽 대리점', toProduct: 'COWAY_RENTAL', toProductLabel: '코웨이 렌탈',
            purposeCode: 'CROSS_MKT_MOBILE_TO_RENTAL',
            purpose: '휴대폰을 상담한 고객에게 코웨이 B픽 대리점이 코웨이 렌탈 상품·프로모션 안내 및 상담 권유 (휴대폰 판매·접수 재개 전 차단)',
            items: ['성명(필요 시)', '연락처', '휴대폰 관심 상품'],
            retention: '제공일부터 최대 2년 (철회·목적 소멸 시 지체 없이 파기)',
            approved: false
          }
        ]
      }
    },
    retention: {
      consultationDays: 90,        /* 일반 상담정보: 상담 종료일로부터 90일 보관 후 지체 없이 파기 */
      noResponseCloseDays: 30,     /* 마지막 실제 회신 요청 후 30일 무응답 시 종료 */
      marketingMaxYears: 2,        /* 마케팅: 유효 동의일부터 최대 2년 또는 철회·목적 소멸 중 먼저 도래 */
      reconfirmYears: 2,           /* 법정 2년 수신동의 확인 주기(보존 근거 아님) */
      withdrawalNoticeDays: 14,    /* 동의·거부·철회 처리 결과 14일 이내 통지 */
      /* 전자상거래법 시행령 제6조 — 실제 해당 거래기록 기준이며 단순 상담 개인정보 전체에 적용하지 않음 */
      legalRecords: [
        { kind: '표시·광고 기록', months: 6 },
        { kind: '계약·청약철회·결제·공급 기록', months: 60 },
        { kind: '소비자 불만·분쟁 기록', months: 36 }
      ],
      securityLogs: '접근권한 부여·변경·말소 내역 최소 3년, 정보주체를 제외한 시스템 접속자 로그 최소 1년(5만명 이상·고유식별정보·민감정보·기간통신사업자 해당 시 최소 2년) — 실제 적용대상 확인 필요',
      timezone: 'Asia/Seoul'
    },
    /* 위탁·제3자·국외이전: 실제 계약·흐름 확인 전 확정하지 않음 (추정 금지) */
    processingStatus: {
      thirdParty: '원칙적으로 별도 적법 근거 없이 외부 제공하지 않음. 실제 제공 시 수령 법인·목적·항목·보유기간·거부권을 제공 전에 표시하고 필요한 별도 동의를 얻음. 관련 정보가 미확정이면 제공 기능을 차단.',
      outsourcing: '수탁자의 정확한 명칭, 위탁업무, 재수탁자, 연락 경로/감독 근거 확정 후 공개 (확인 필요). 계약·약관 확인 전에는 위탁이 없다거나 모든 본사 위탁이라고 단정하지 않음.',
      crossBorder: 'Google Workspace/Apps Script/Sheets/Gmail, 기타 호스팅·분석·메시징의 실제 정보 저장·조회·이전 여부와 소재국·수령자·목적·항목·시기/방법·보유기간·거부 방법/효과 및 적법 근거를 파악해야 함 (확인 필요). 확정 전 미확정 이전은 차단.'
    }
  };

  /* ---------- 법정 문서 버전 (LEGAL_VERSION) ---------- */
  var LEGAL_DOCS = {
    terms: {
      key: 'terms', docType: 'TERMS', title: '이용약관', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 초안(비회원 상담형) — 최초 작성 (이전 버전 없음)'
    },
    privacy: {
      key: 'privacy', docType: 'PRIVACY_POLICY', title: '개인정보처리방침', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 초안(사업자별 생성) — 최초 작성 (이전 버전 없음)'
    },
    contractGuide: {
      key: 'contractGuide', docType: 'CONTRACT_GUIDE', title: '가입 및 계약 안내', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 — 기존 12/24 코웨이 확정 문구·인터넷 V1.6 조건 무변경 정리'
    },
    subsidyRefund: {
      key: 'subsidyRefund', docType: 'SUBSIDY_REFUND_GUIDE', title: '가입지원금 및 반환 안내', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 — 기존 가입지원금 반환 규정(12/24 대표 확정본) 문구·조건 무변경'
    },
    supportFaq: {
      key: 'supportFaq', docType: 'SUPPORT_FAQ', title: '고객지원 및 FAQ', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 — 기존 고객 FAQ·고객센터 운영시간 통합'
    },
    businessInfo: {
      key: 'businessInfo', docType: 'BUSINESS_INFO', title: '사업자정보확인', version: 'V1.2',
      effectiveAt: '2027-01-01', effectiveNote: '시행일 2027-01-01',
      approvalStatus: 'APPROVED',
      changeSummary: 'V1.2 — 사업자 등록증 표시사항 통합'
    }
  };

  /* ---------- 페이지 적용표 (PAGE_REGISTRY) ---------- */
  var PAGES = [
    { pageId: 'home', route: '/', file: 'index.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: ['COWAY_RENTAL', 'TELECOM_INTERNET'], role: 'INFORMATION_AND_CONSULT_LINK', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'coway', route: '/coway/', file: 'coway/index.html', footerType: 'RENTAL', businessIds: ['RENTAL'], serviceTypes: ['COWAY_RENTAL'], role: 'INFORMATION', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'coway-photo', route: '/coway-photo/', file: 'coway-photo/index.html', footerType: 'RENTAL', businessIds: ['RENTAL'], serviceTypes: ['COWAY_RENTAL'], role: 'INFORMATION', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'internet', route: '/internet/', file: 'internet/index.html', footerType: 'TELECOM', businessIds: ['TELECOM'], serviceTypes: ['TELECOM_INTERNET'], role: 'QUOTE_SELF_SERVICE', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'internet-chart', route: '/internet-chart/', file: 'internet-chart/index.html', footerType: 'TELECOM', businessIds: ['TELECOM'], serviceTypes: ['TELECOM_INTERNET'], role: 'INFORMATION', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'landing-coway', route: '/landing/coway/', file: 'landing/coway/index.html', footerType: 'RENTAL', businessIds: ['RENTAL'], serviceTypes: ['COWAY_RENTAL'], role: 'INTAKE', canView: true, canIntake: true, canTransfer: false },
    { pageId: 'landing-internet', route: '/landing/internet/', file: 'landing/internet/index.html', footerType: 'TELECOM', businessIds: ['TELECOM'], serviceTypes: ['TELECOM_INTERNET'], role: 'INTAKE', canView: true, canIntake: true, canTransfer: false },
    { pageId: 'landing-integrated', route: '/landing/integrated/', file: 'landing/integrated/index.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: ['COWAY_RENTAL', 'TELECOM_INTERNET'], role: 'INTAKE_INTEGRATED', canView: true, canIntake: true, canTransfer: false, requireBusinessSelection: true },
    { pageId: 'policy-terms', route: '/policy/terms.html', file: 'policy/terms.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'policy-privacy', route: '/policy/privacy.html', file: 'policy/privacy.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'policy-contract-guide', route: '/policy/contract-guide.html', file: 'policy/contract-guide.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'policy-subsidy-refund', route: '/policy/subsidy-refund.html', file: 'policy/subsidy-refund.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'policy-support-faq', route: '/policy/support-faq.html', file: 'policy/support-faq.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'policy-business-info', route: '/policy/business-info.html', file: 'policy/business-info.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: [], role: 'LEGAL', canView: true, canIntake: false, canTransfer: false },
    { pageId: 'customer', route: '/customer/', file: 'customer/index.html', footerType: 'INTEGRATED', businessIds: ['RENTAL', 'TELECOM'], serviceTypes: ['COWAY_RENTAL', 'TELECOM_INTERNET'], role: 'SHARE_LIST_INTERNAL', canView: false, canIntake: false, canTransfer: false, noindex: true },
    /* 휴대폰(보류/차단) — 공개 경로·접수·광고 차단 상태 유지. 직접 URL 접근 시에도 상품·폼 없음 */
    /* 휴대폰 경로 공통 푸터 = TELECOM(다쏜다 B픽통신점). 판매·접수·노출 차단 플래그(public/intake=false)는 그대로 유지 */
    { pageId: 'mobile', route: '/mobile/', file: 'mobile/index.html', footerType: 'TELECOM', businessIds: ['TELECOM'], serviceTypes: ['MOBILE'], role: 'BLOCKED_NOTICE', canView: false, canIntake: false, canTransfer: false, noindex: true, salesDisabled: true },
    { pageId: 'landing-mobile', route: '/landing/mobile/', file: 'landing/mobile/index.html', footerType: 'TELECOM', businessIds: ['TELECOM'], serviceTypes: ['MOBILE'], role: 'BLOCKED_NOTICE', canView: false, canIntake: false, canTransfer: false, noindex: true, salesDisabled: true },
    { pageId: 'hub', route: '/hub/', file: 'hub/index.html', footerType: null, businessIds: [], serviceTypes: [], role: 'INTERNAL_REDIRECT', canView: false, canIntake: false, canTransfer: false, noindex: true }
  ];

  /* ---------- 루트 SEO (대표 결정 2026.12.31: 코웨이·인터넷·IPTV·휴대폰 4개 모두 포함) ----------
     SEO 문구에 휴대폰을 포함하되 실제 휴대폰 판매·접수·공개 플래그(SERVICES.MOBILE)는 false 유지(문구와 판매 활성화 분리). */
  var ROOT_SEO = {
    title: '복헌수 | B픽몰 — 코웨이·인터넷·IPTV·휴대폰 상담',
    description: '코웨이 B픽 대리점·다쏜다 B픽통신점 대표 복헌수 모바일 명함. 코웨이 렌탈 프로모션, 인터넷·IPTV 6사 요금표, 휴대폰 가격·개통 상담을 한눈에 확인하고 직접 상담받으세요.',
    keywords: '복헌수, B픽몰, 코웨이 B픽 대리점, 다쏜다 B픽통신점, 코웨이 렌탈 프로모션, 정수기 렌탈, 인터넷 요금표, IPTV 요금, 휴대폰 가격, 휴대폰 개통, 천안 코웨이, 천안 인터넷, 천안 휴대폰',
    ogTitle: '복헌수 | B픽몰 — 코웨이·인터넷·IPTV·휴대폰 상담',
    ogDescription: '코웨이 B픽 대리점·다쏜다 B픽통신점 대표 복헌수 모바일 명함. 코웨이 렌탈 프로모션, 인터넷·IPTV 6사 요금표, 휴대폰 가격·개통 상담을 한눈에 확인하고 직접 상담받으세요.',
    ogImageAlt: '복헌수 | B픽몰 — 코웨이·인터넷·IPTV·휴대폰 상담',
    knowsAbout: ['코웨이 렌탈', '정수기 렌탈', '인터넷', 'IPTV', '휴대폰 개통'],
    requiredTerms: ['코웨이', '인터넷', 'IPTV', '휴대폰'],
    note: 'SEO 문구에 휴대폰을 포함하되 휴대폰 판매·접수·공개 플래그(MOBILE)는 false 유지 — 안내·검색 문구와 판매 활성화 분리'
  };

  /* ---------- 루트 대표 배너 (대표 결정 2026.12.31: 기존 banner.webp 재사용) ----------
     이미지에 휴대폰·알뜰폰 문구가 포함되어 있으나 브랜드·안내 배너로만 노출하며
     휴대폰 판매·접수·공개 활성화 플래그(SERVICES.MOBILE=false)와는 분리한다. */
  var COMPONENTS = {
    rootBanner: {
      enabled: true,
      kind: 'BRAND_INFO_BANNER',
      src: 'assets/card/banner.webp',
      width: 900,
      height: 675,
      ariaLabel: 'B픽 대표 배너',
      alt: 'B픽 · 대표 복헌수 — 대표랑 하는 계약이, 가장 좋은 조건이어야 합니다. 렌탈부터 인터넷·IPTV·휴대폰·알뜰폰까지 대표가 직접 비교하고 상담합니다.',
      salesActivationSeparated: true,
      note: '기존 대표 배너 이미지 재사용(파일 보존). 브랜드·안내 배너로만 노출하며 휴대폰 판매·접수·공개 플래그(SERVICES.MOBILE)는 계속 비활성/승인 대기 상태와 분리한다.'
    }
  };

  /* ---------- 향후 확장 예약 구조 (현재 비활성) ----------
     공동구매: 설정 플래그(GROUP_BUY: false) · 예약 라우트 · 모듈 슬롯을 그대로 유지한다.
     flag=false 인 동안 화면·동의·광고·접수·sitemap·링크 노출은 0건이어야 한다. */
  var EXPANSION = {
    GROUP_BUY: {
      featureFlag: 'GROUP_BUY',
      enabled: false,
      public: false,
      intake: false,
      marketing: false,
      status: 'RESERVED_INACTIVE',
      route: '/group-buy/',
      pageId: 'group-buy',
      moduleName: 'groupBuy',
      moduleSlot: 'bp-slot-group-buy',
      navEntry: false,
      sitemap: false,
      note: '향후 공동구매 확장용 예약 플래그·라우트·모듈 슬롯. 현재 비활성(GROUP_BUY:false) — 공개 화면·동의·광고·접수·sitemap 노출 없음.'
    }
  };

  /* ---------- 도우미 함수 ---------- */
  function getBusiness(id) { return BUSINESSES[id] || null; }
  function getFooterBusinesses(type) {
    if (type === 'INTEGRATED') return [BUSINESSES.RENTAL, BUSINESSES.TELECOM];
    if (type === 'RENTAL') return [BUSINESSES.RENTAL];
    if (type === 'TELECOM') return [BUSINESSES.TELECOM];
    return [];
  }
  function getService(code) { return SERVICES[code] || null; }
  function isServicePublic(code) { var s = SERVICES[code]; return !!(s && s.public === true); }
  function isIntakeAllowed(code) { var s = SERVICES[code]; return !!(s && s.intake === true && s.public === true); }
  function isProductAllowedForBusiness(serviceCode, businessId) {
    var s = SERVICES[serviceCode];
    return !!(s && s.public === true && s.businessId === businessId);
  }
  function canIntakeBusiness(businessId, serviceCode) {
    var b = BUSINESSES[businessId];
    if (!b) return false;
    var code = serviceCode || b.serviceType;
    return isIntakeAllowed(code) && isProductAllowedForBusiness(code, businessId);
  }
  function policyLinks(base) {
    var b = base || '';
    return COMMON.policyLinks.map(function (l) {
      return { key: l.key, label: l.label, href: b + l.path, emphasize: !!l.emphasize };
    });
  }
  function getPage(routeOrFile) {
    for (var i = 0; i < PAGES.length; i++) {
      if (PAGES[i].route === routeOrFile || PAGES[i].file === routeOrFile || PAGES[i].pageId === routeOrFile) return PAGES[i];
    }
    return null;
  }
  function copyright(year) {
    return COMMON.copyrightTemplate.replace('{year}', String(year || new Date().getFullYear()));
  }
  function hostingProviderText() {
    if (COMMON.hostingProvider) return COMMON.hostingProvider;
    return '확인 필요 (실제 계약상 호스팅 제공자 확인 전 · 후보 ' + COMMON.hostingProviderCandidate + ', 공개 미확정)';
  }
  function getCrossCombinations() { return CONSENT.optional.crossShare.combinations || []; }
  function getCrossCombination(id) {
    var list = getCrossCombinations();
    for (var i = 0; i < list.length; i++) { if (list[i].id === id) return list[i]; }
    return null;
  }
  function getCrossCombinationsForContext(context) {
    var list = getCrossCombinations();
    if (context === 'INTEGRATED') return list.slice();
    return list.filter(function (c) { return c.fromBusinessId === context; });
  }

  return {
    META: META,
    COMMON: COMMON,
    BUSINESSES: BUSINESSES,
    SERVICES: SERVICES,
    MARKETING: MARKETING,
    CONSENT: CONSENT,
    LEGAL_DOCS: LEGAL_DOCS,
    PAGES: PAGES,
    getBusiness: getBusiness,
    getFooterBusinesses: getFooterBusinesses,
    getService: getService,
    isServicePublic: isServicePublic,
    isIntakeAllowed: isIntakeAllowed,
    isProductAllowedForBusiness: isProductAllowedForBusiness,
    canIntakeBusiness: canIntakeBusiness,
    policyLinks: policyLinks,
    getPage: getPage,
    copyright: copyright,
    hostingProviderText: hostingProviderText,
    ROOT_SEO: ROOT_SEO,
    COMPONENTS: COMPONENTS,
    EXPANSION: EXPANSION,
    getCrossCombinations: getCrossCombinations,
    getCrossCombination: getCrossCombination,
    getCrossCombinationsForContext: getCrossCombinationsForContext
  };
});
