export interface HeaderEntry {
  key: string;
  value: string;
}

/**
 * 전 경로에 붙는 보안 헤더. 개발 서버는 HMR용 'unsafe-eval'이 필요하고,
 * http://localhost 와 http LAN 주소(폰 테스트)를 깨는 upgrade-insecure-requests, HSTS는 production에서만 낸다.
 * script-src의 'unsafe-inline'은 PPR/정적 프리렌더의 RSC 인라인 스크립트 때문이다(nonce와 PPR은 함께 쓸 수 없다).
 */
export function buildSecurityHeaders(isDev: boolean): HeaderEntry[] {
  const csp = [
    "default-src 'self'",
    `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ''}`,
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(isDev ? [] : ['upgrade-insecure-requests']),
  ].join('; ');

  return [
    { key: 'Content-Security-Policy', value: csp },
    { key: 'X-Frame-Options', value: 'DENY' },
    { key: 'X-Content-Type-Options', value: 'nosniff' },
    { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
    {
      key: 'Permissions-Policy',
      value: 'camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()',
    },
    ...(isDev ? [] : [{ key: 'Strict-Transport-Security', value: 'max-age=63072000; includeSubDomains' }]),
  ];
}
