#include <Arduino.h>
#include <esp_rom_crc.h>
#include <esp_timer.h>
#include <hal/adc_ll.h>
#include "lcd_decoder.h"

#if !CONFIG_IDF_TARGET_ESP32S3
#error This ADC fast path requires the ESP32-S3
#endif

// GPIO1..4 = COM1..4, GPIO5..14 = SEG1..10. Read only, in pin order.
// ADC2 (GPIO11..14) requires one-shot reads on the S3. Keep Wi-Fi off.
constexpr unsigned ROWS = 8;
// 4 kHz per pin on native USB. The UART fallback needs 37.5 bytes / row.
#if ARDUINO_USB_CDC_ON_BOOT
constexpr unsigned MIN_ROW_US = 250;
#else
constexpr unsigned MIN_ROW_US = 500;
#endif

struct __attribute__((packed)) Sample {
  uint64_t time_us;
  uint16_t adc[14];
};

struct __attribute__((packed)) Block {
  char magic[4];
  uint32_t sequence;
  Sample rows[ROWS];
  uint32_t crc;
};
static_assert(sizeof(Block) == 300, "Packet layout must match lcd_stream.py");

union Message {
  Block block;
  Weight weight;
};

QueueHandle_t pending;

void transmit(void *) {
  Message message;
  for (;;) {
    xQueueReceive(pending, &message, portMAX_DELAY);
    auto *data = reinterpret_cast<uint8_t *>(&message);
    size_t size = data[3] == '2' ? sizeof(Weight) : sizeof(Block);
    uint32_t crc = esp_rom_crc32_le(0, data, size - 4);
    memcpy(data + size - 4, &crc, sizeof(crc));
    Serial.write(data, size);
  }
}

// Arduino initializes the pads, units, attenuation and calibration once.
// Both ADCs are reserved exclusively for this task. Reuse those settings
// across conversions instead of reconfiguring the unit on every sample.
static inline uint16_t readChannel(adc_unit_t unit, int channel) {
  const auto done = unit == ADC_UNIT_1 ? ADC_LL_EVENT_ADC1_ONESHOT_DONE
                                      : ADC_LL_EVENT_ADC2_ONESHOT_DONE;
  adc_oneshot_ll_set_channel(unit, static_cast<adc_channel_t>(channel));
  adc_oneshot_ll_start(unit, true);
  const int64_t deadline = esp_timer_get_time() + 100;
  while (!adc_oneshot_ll_get_event(done)) {
    if (esp_timer_get_time() >= deadline) return UINT16_MAX;
  }
  const uint32_t raw = adc_oneshot_ll_get_raw_result(unit);
  return adc_oneshot_ll_raw_check_valid(unit, raw) ? raw & 0xfff : UINT16_MAX;
}

void setup() {
  Serial.setTxBufferSize(4096);
  Serial.begin(921600);
  analogReadResolution(12);
  analogSetAttenuation(ADC_11db);
  for (int pin = 1; pin <= 14; ++pin) analogRead(pin);

  pending = xQueueCreate(12, sizeof(Message));
  if (!pending || xTaskCreatePinnedToCore(transmit, "lcd_tx", 4096, nullptr,
                                          2, nullptr, 0) != pdPASS) {
    abort();
  }
}

void loop() {
  static LcdDecoder decoder;
  static Message raw = { .block = {{'L','C','D','1'}, 0, {}, 0} };
  static Message result = { .weight = {{'L','C','D','2'}} };
  static int64_t rawUntil = 0, lastReport = 0;
  static uint16_t invalid = 0;
  auto &block = raw.block;
  auto &weight = result.weight;
  // Optional raw stream expires if the host leaves or disconnects.
  while (Serial.available()) {
    int cmd = Serial.read();
    if (cmd == 'R') rawUntil = esp_timer_get_time() + 3000000;
    if (cmd == 'D') rawUntil = 0;
  }
  for (auto &row : block.rows) {
    const int64_t now = esp_timer_get_time();
    row.time_us = now;
    uint16_t adc[14];
    for (int i = 0; i < 10; ++i) adc[i] = readChannel(ADC_UNIT_1, i);
    for (int i = 0; i < 4; ++i) adc[10 + i] = readChannel(ADC_UNIT_2, i);
    bool ok = true;
    for (uint16_t code : adc) ok &= code <= 4095;
    if (!ok && invalid < UINT16_MAX) ++invalid;
    if (now < rawUntil) memcpy(row.adc, adc, sizeof(adc));
    const bool complete = ok && decoder.push(now, adc, weight);
    if (complete || now - lastReport >= 100000) {
      if (!complete) {
        weight.flags = 0;   // heartbeat: no current scan, no valid weight
        weight.start_us = weight.end_us = now;
        weight.unit = '-';
        weight.value = 0;
        memset(weight.cols, 0, sizeof(weight.cols));
        memset(weight.digits, ' ', sizeof(weight.digits));
      }
      weight.invalid_rows = invalid;
      xQueueSend(pending, &result, 0);
      ++weight.sequence;
      lastReport = now;
    }
    const uint32_t elapsed = esp_timer_get_time() - now;
    if (elapsed < MIN_ROW_US) delayMicroseconds(MIN_ROW_US - elapsed);
  }
  if (block.rows[ROWS-1].time_us < rawUntil) xQueueSend(pending, &raw, 0);
  ++block.sequence;
  if ((block.sequence & 511) == 0) delay(1);
}
