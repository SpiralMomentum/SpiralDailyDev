import { describe, expect, it } from 'vitest';
import { buildSecurityHeaders } from './securityHeaders';

const get = (h: { key: string; value: string }[], k: string) => h.find((x) => x.key === k)?.value;

describe('buildSecurityHeaders', () => {
  const prod = buildSecurityHeaders(false);
  const dev = buildSecurityHeaders(true);
  it('production CSP', () => {
    const csp = get(prod, 'Content-Security-Policy')!;
    expect(csp.split('; ')).toEqual([
      "default-src 'self'",
      "script-src 'self' 'unsafe-inline'",
      "style-src 'self' 'unsafe-inline'",
      "img-src 'self' data: blob:",
      "font-src 'self'",
      "connect-src 'self'",
      "object-src 'none'",
      "base-uri 'self'",
      "form-action 'self'",
      "frame-ancestors 'none'",
      'upgrade-insecure-requests',
    ]);
    expect(csp).not.toContain('unsafe-eval');
  });
  it('production 나머지 헤더', () => {
    expect(get(prod, 'X-Frame-Options')).toBe('DENY');
    expect(get(prod, 'X-Content-Type-Options')).toBe('nosniff');
    expect(get(prod, 'Referrer-Policy')).toBe('strict-origin-when-cross-origin');
    expect(get(prod, 'Permissions-Policy')).toBe(
      'camera=(), microphone=(), geolocation=(), payment=(), usb=(), browsing-topics=()',
    );
    expect(get(prod, 'Strict-Transport-Security')).toBe('max-age=63072000; includeSubDomains');
  });
  it('dev는 unsafe-eval을 허용하고 http LAN을 깨는 upgrade-insecure-requests와 HSTS를 뺀다', () => {
    const csp = get(dev, 'Content-Security-Policy')!;
    expect(csp).toContain("script-src 'self' 'unsafe-inline' 'unsafe-eval'");
    expect(csp).not.toContain('upgrade-insecure-requests');
    expect(get(dev, 'Strict-Transport-Security')).toBeUndefined();
    expect(get(dev, 'X-Frame-Options')).toBe('DENY');
  });
});
