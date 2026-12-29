// Compile with a host C++ compiler to exercise the actual firmware decoder.
#include "../firmware/LCD_S3/lcd_decoder.h"
#include <cstdio>

int main() {
  LcdDecoder decoder;
  Weight out = {{'L','C','D','2'}};
  uint64_t t;
  uint16_t adc[14];
  while (fread(&t, sizeof(t), 1, stdin)) {
    if (fread(adc, sizeof(adc), 1, stdin) != 1) return 1;
    if (decoder.push(t, adc, out)) {
      fwrite(&out, sizeof(out), 1, stdout);
      ++out.sequence;
    }
  }
}
