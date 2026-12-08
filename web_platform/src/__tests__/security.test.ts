import { describe, expect, it } from 'vitest';
import { validateBackendUrl } from '../lib/apiClient';
import { formatCsvRow, sanitizeCsvCell } from '../lib/csvSanitize';

describe('Phase 44 Security Controls', () => {
  it('blocks extended private, benchmarking, NAT64, site-local, multicast, and IPv4-compat URLs', () => {
    const unsafeUrls = [
      'https://198.18.0.1/',
      'https://192.0.0.1/',
      'https://224.0.0.1/',
      'https://[::169.254.169.254]/',
      'https://[::7f00:1]/',
      'https://[64:ff9b::169.254.169.254]/',
      'https://[64:ff9b:1::1]/',
      'https://[fec0::1]/',
      'https://[ff02::1]/',
    ];
    for (const url of unsafeUrls) {
      expect(validateBackendUrl(url)).toBeNull();
    }
  });

  it('sanitizes CSV formulas including leading whitespace/tab/CR and escapes RFC-4180 quotes', () => {
    expect(sanitizeCsvCell('=1+1')).toBe("'=1+1");
    expect(sanitizeCsvCell('   =cmd|"/C calc"!A0')).toBe("'   =cmd|\"/C calc\"!A0");
    expect(sanitizeCsvCell('\t+SUM(A1:A2)')).toBe("'\t+SUM(A1:A2)");
    expect(sanitizeCsvCell('\r-2+3')).toBe("'\r-2+3");
    expect(sanitizeCsvCell('   @malicious')).toBe("'   @malicious");
    expect(sanitizeCsvCell('Hello "World"\u0000')).toBe('Hello "World"');

    const row = formatCsvRow(['   =cmd', 'Ramesh "Kumar"', '123']);
    expect(row).toBe('"\'   =cmd","Ramesh ""Kumar""","123"');
  });
});
