//************************************************
//  FILE    :_atmobase.ino
//  DATE    :2026/11/10
//  DESCRIPTION :Temperature and humidity measure
//  BOARD TYPE  :M5StampC3U
//  AUTHOR      :inteGN
//************************************************


//// Includes
#include <Arduino.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/queue.h"
#include "esp_freertos_hooks.h"
#include <sys/time.h>
#include <time.h>
#include <Wire.h>
#include <Adafruit_NeoPixel.h>
#include "AE_SHT31.h"           //SHT31 header by AKIZUKI DENSHI TSUSHO CO.,LTD.


//// Configuration of this mcu
#define   MCU03     //or MCU01, MCU02 or MCU04


//// Queue size configuration
#define   WIFI_QUEUE_SIZE       16


//// Definitions
typedef enum {
    WIFI_CMD_CONNECT,
    WIFI_CMD_DISCONNECT
} WifiCommand_t;

//Quick-and-dirty implementation: Excessive serial logging may cause crashes or malfunctions.
#define   DEBUG_QU_ENABLE       0         //1=enable, 0=disable
#define   DEBUG_WF_ENABLE       0         //1=enable, 0=disable
#define   DEBUG_FB_ENABLE       0         //1=enable, 0=disable

#if DEBUG_QU_ENABLE
  #define DBG_QU_PRINT(x)       Serial.print(x)
  #define DBG_QU_PRINTLN(x)     Serial.println(x)
  #define DBG_QU_PRINTF(...)    Serial.printf(__VA_ARGS__)
#else
  #define DBG_QU_PRINT(x)
  #define DBG_QU_PRINTLN(x)
  #define DBG_QU_PRINTF(...)
#endif
#if DEBUG_WF_ENABLE
  #define DBG_WF_PRINT(x)       Serial.print(x)
  #define DBG_WF_PRINTLN(x)     Serial.println(x)
  #define DBG_WF_PRINTF(...)    Serial.printf(__VA_ARGS__)
#else
  #define DBG_WF_PRINT(x)
  #define DBG_WF_PRINTLN(x)
  #define DBG_WF_PRINTF(...)
#endif
#if DEBUG_FB_ENABLE
  #define DBG_FB_PRINT(x)       Serial.print(x)
  #define DBG_FB_PRINTLN(x)     Serial.println(x)
  #define DBG_FB_PRINTF(...)    Serial.printf(__VA_ARGS__)
#else
  #define DBG_FB_PRINT(x)
  #define DBG_FB_PRINTLN(x)
  #define DBG_FB_PRINTF(...)
#endif


//// Objects and rams
QueueHandle_t       wifiQueue;
QueueHandle_t       wifiCmdQueue;
Adafruit_NeoPixel strip(1, 2, NEO_GRB + NEO_KHZ800);
AE_SHT31            sht31 = AE_SHT31(0x45);

const char* ntpServer = "ntp.nict.jp";
const long  gmtOffset_sec = 0;          //sync to utc
const int   daylightOffset_sec = 0;     //no summer-time

//payload struct
          struct      LogPayload {
                        char  raw_line[256];
                     };


////Queue handling functions
//waste oldest at full queue
void push_to_queue_overwrite(QueueHandle_t queue, const LogPayload* payload, const char* name) {
  if (xQueueSend(queue, payload, 0) != pdTRUE) {
    LogPayload dummy;
    xQueueReceive(queue, &dummy, 0);        //drop oldest queue
    xQueueSend(queue, payload, 0);          //retry newest queuing
    DBG_QU_PRINTF("[Queue Warning] %s Queue Full -> Dropped OLDEST: %s\n", name, dummy.raw_line);
  }
}

//dispatch sentence
void dispatch_log_sentence(const char* sentence_str) {
  LogPayload payload;
  strncpy(payload.raw_line, sentence_str, sizeof(payload.raw_line) - 1);
  payload.raw_line[sizeof(payload.raw_line) - 1] = '\0';
  DBG_QU_PRINTF("[Queue Dispatch] %s\n", payload.raw_line);
  push_to_queue_overwrite(wifiQueue, &payload, "WiFi");
}


//// Initial setup of RTC
void setInitialInternalTime(int year, int month, int day, int hour, int minute, int second) {
  struct tm tm_init;
  tm_init.tm_year = year - 1900;
  tm_init.tm_mon = month - 1;
  tm_init.tm_mday = day;
  tm_init.tm_hour = hour;
  tm_init.tm_min = minute;
  tm_init.tm_sec = second;
  tm_init.tm_isdst = -1;
  time_t t = mktime(&tm_init);
  struct timeval tv = { .tv_sec = t, .tv_usec = 0 };
  settimeofday(&tv, NULL);
}


//// Setup
void setup() {
//gemeral setup
  Serial.begin(115200);
  Serial.setTxTimeoutMs(10);
  strip.begin();
  strip.show();
  strip.setPixelColor(0, strip.Color(8, 0, 0));
  strip.show();
  sht31.SoftReset();
  sht31.Heater(0);
  strip.setPixelColor(0, strip.Color(0, 0, 0));
  strip.show();
  delay(500);

//queue and task setup
  wifiQueue = xQueueCreate(WIFI_QUEUE_SIZE, sizeof(LogPayload)); 
  wifiCmdQueue = xQueueCreate(8, sizeof(WifiCommand_t));
  xTaskCreate(task_rtdb_send, "TaskRTDB", 8192, NULL, 4, NULL);       //32 kByte, priority 4
  xTaskCreate(task_wifi_worker, "TaskWIFI", 4096, NULL, 6, NULL);     //16 kByte, priority 6

//wifi initialize
  connect_wifi();
  for (uint8_t i=0;i<5;i++) {
    strip.setPixelColor(0, strip.Color(8, 2, 0));
    strip.show();
    delay(100);
    strip.setPixelColor(0, strip.Color(0, 0, 0));
    strip.show();
    delay(900);
  }

//ntp sync. setup
  setInitialInternalTime(2025, 1, 1, 0, 0, 0);
  configTime(gmtOffset_sec, daylightOffset_sec, ntpServer);

}


//// Main loop
void loop() {
  static uint16_t pastSecond = 0;
  static uint16_t count = 0;
  static float sumTemperature = 0.0f;
  static float sumHumidity = 0.0f;
  static bool  wasNtpSync = false;
  char bufferEnv[64];
  bool retToZero = false;
  struct tm timeInfo;
  getLocalTime(&timeInfo, 0);
  uint16_t nowSecond = timeInfo.tm_sec;

  if (nowSecond != pastSecond) {
    if ((nowSecond % 10) < (pastSecond % 10)) {retToZero = true;}
    else                                      {retToZero = false;}
    pastSecond = nowSecond;
    strip.setPixelColor(0, strip.Color(0, 0, 2));
    strip.show();
    sht31.GetTempHum();
    sumTemperature += sht31.Temperature();
    sumHumidity    += sht31.Humidity();
    count++;
    if (timeInfo.tm_year > (2025 - 1900)) {wasNtpSync = true;}
    strip.setPixelColor(0, strip.Color(0, 0, 0));
    strip.show();

    if (retToZero && (count > 0)) {
      strip.setPixelColor(0, strip.Color(8, 0, 0));
      strip.show();
      snprintf(bufferEnv, sizeof(bufferEnv), "$ENV,%02d%02d%02d.00,%02d%02d%02d,%.2f,%.2f",
        timeInfo.tm_hour,
        timeInfo.tm_min,
        nowSecond,
        timeInfo.tm_mday,
        timeInfo.tm_mon + 1,
        timeInfo.tm_year % 100,
        sumTemperature / (float)count, 
        sumHumidity / (float)count
      );
      sumTemperature = 0.0f;
      sumHumidity    = 0.0f;
      count = 0;
      if (wasNtpSync) {
        dispatch_log_sentence(bufferEnv);
      }
      Serial.println(bufferEnv);
      strip.setPixelColor(0, strip.Color(0, 0, 0));
      strip.show();
    }
  }

  if (Serial.availableForWrite() >= 64) {
    Serial.setTxTimeoutMs(10);
  }
  else {
    Serial.setTxTimeoutMs(0);     //avoid long wait if no terminal connection
  }
  vTaskDelay(pdMS_TO_TICKS(100));
}



