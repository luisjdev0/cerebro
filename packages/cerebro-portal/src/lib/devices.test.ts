import { describe, expect, it } from 'vitest';
import { davAddress } from './devices';

describe('davAddress', () => {
  it('uses the public address when there is one', () => {
    expect(davAddress('https://cerebro.example.com', 'http://192.168.1.10:8080')).toEqual({
      server: 'cerebro.example.com',
      url: 'https://cerebro.example.com/dav/',
      secure: true,
    });
  });

  it('falls back to the address in the browser, keeping the port', () => {
    expect(davAddress(null, 'http://192.168.1.10:8080')).toEqual({
      server: '192.168.1.10:8080',
      url: 'http://192.168.1.10:8080/dav/',
      secure: false,
    });
  });
});
