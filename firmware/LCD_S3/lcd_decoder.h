#pragma once
#include <stdint.h>
#include <string.h>

// Independent of the ADC and transport so captured rows can be tested on a PC.
struct __attribute__((packed)) Weight {
  char magic[4];
  uint32_t sequence;
  uint64_t start_us, end_us;
  uint8_t cols[10];   // COM1 is bit 3, COM4 is bit 0
  char digits[4];
  char unit;          // g = grams, o = tenths of an ounce, '-' = unknown
  uint8_t flags;
  int16_t value;
  uint16_t invalid_rows;
  uint32_t crc;
};
static_assert(sizeof(Weight) == 48, "LCD2 packet size");

class LcdDecoder {
 public:
  enum : uint8_t { Valid=1, Stable=2, Negative=4, Tare=8, Scan=16 };

  bool push(uint64_t now, const uint16_t *adc, Weight &out) {
    // The three unselected COMs move together. Reference SEG voltages
    // to that plateau so common-mode shifts cannot change the digit.
    int lo = 0, hi = 0;
    for (int i = 1; i < 4; ++i) {
      if (adc[i] < adc[lo]) lo = i;
      if (adc[i] > adc[hi]) hi = i;
    }
    if (adc[hi] - adc[lo] < 1700) return false;
    int sum = adc[0] + adc[1] + adc[2] + adc[3];
    bool low = sum > 2*(adc[hi] + adc[lo]);
    int selected = low ? lo : hi;
    const int base = (sum - adc[selected])/3;
    if (low ? (base < 1550 || base > 3200) : (base < 400 || base > 2050)) return false;
    for (int i = 0; i < 4; ++i)
      if (i != selected && (adc[i] < base-260 || adc[i] > base+260)) return false;
    const int slot = selected*2 + low;
    uint16_t bits = 0;
    for (int i = 0; i < 10; ++i) {
      int delta = adc[i+4] - base;
      if (low) delta = -delta;
      if (delta > 1850 || delta < -1900 || (delta > -620 && delta < 620)) return false;
      if (delta < 0) bits |= 1u << i;
    }
    if (now - start > 17500) count = 0;
    if (count && slot == count-1) return false;
    if (slot == 0) {
      start = now;
      count = 0;
    }
    if (slot != count || (low && parts[slot/2] != bits)) {
      count = 0;
      return false;
    }
    parts[slot/2] = bits;
    if (++count < 8) return false;
    count = 0;
    if (now - start < 12500 || now - start > 16500) return false;

    out.start_us = start;
    out.end_us = now;
    for (int i = 0; i < 10; ++i) {
      uint8_t col = 0;
      for (uint16_t part : parts) col = (col << 1) | ((part >> i) & 1);
      out.cols[i] = col;
    }
    const bool repeat = start - previous >= 14000 && start - previous <= 19000 &&
                        memcmp(last, out.cols, 10) == 0;
    previous = start;
    memcpy(last, out.cols, 10);
    interpret(out, repeat);
    return true;
  }

 private:
  static void interpret(Weight &out, bool repeat) {
    static constexpr uint8_t code[] = {0xbe,0x06,0x7c,0x5e,0xc6,0xda,0xfa,0x0e,0xfe,0xde};
    const uint8_t *c = out.cols;
    const bool dot = c[7] & 1;
    out.unit = c[1] == 8 && !dot ? 'g' : c[1] == 4 && dot ? 'o' : '-';
    out.flags = Scan | (c[0] & 4 ? Negative : 0) | (c[0] & 2 ? Tare : 0);
    bool valid = true, seen = false;
    int magnitude = 0;
    for (int i = 0; i < 4; ++i) {
      int j = 2 + i*2;
      uint8_t pair = (c[j] << 4) | c[j+1];
      if (j == 6) pair &= 0xfe;  // SEG8/COM4 is the decimal, not a digit segment
      if (!pair && !seen) {
        out.digits[i] = ' ';
        continue;
      }
      seen = true;
      int digit = 0;
      while (digit < 10 && code[digit] != pair) ++digit;
      out.digits[i] = digit == 10 ? '?' : '0' + digit;
      valid &= digit != 10;
      magnitude = magnitude * 10 + digit;
    }
    out.value = 0;
    if (!seen || !valid) return;
    if (repeat) out.flags |= Stable;
    if (out.unit == '-' || (c[0] & 9)) return;
    out.flags |= Valid;
    out.value = (out.flags & Negative) ? -magnitude : magnitude;
  }

  int count = 0;
  uint64_t start = 0, previous = 0;
  uint16_t parts[4] = {};
  uint8_t last[10] = {};
};
