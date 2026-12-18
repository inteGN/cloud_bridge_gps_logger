# src/atmobase

## 使用前の注意 / Before You Use This Code

このフォルダには、Firebase認証情報や WiFi設定を安全に扱うための  
**`secrets_example.h`（ダミー版）と注意書き（firebase_notes.h）** が含まれています。  
コードを使用する前に、必ず注意書きを読み必要な設定を行ってください。  
また、温湿度センサ（SHT31）のライブラリはライセンスの都合上含まれていません。別途ご用意いただくか、ご使用のセンサに合わせてコードを調整してください。  

Before using this code, please read the included  
**`secrets_example.h` (dummy template) and `firebase_notes.h` (usage notes)**  
to understand how to safely configure Firebase credentials and Wi-Fi settings.  
Make sure to update your own credentials before running the firmware.  
Note that the SHT31 sensor library is not included due to licensing considerations; please install it separately or adapt the code to your sensor.  

---

## 機能 / Features

- 気温・湿度の定期計測と平均化処理、およびFirebase Realtime Databaseへのアップロード
- アップロード間隔： 10sec
- NTPによる時刻同期およびデータへのタイムスタンプ付加
- 本体カラーLEDによる動作状態・通信ステータスの表示
- USBシリアル（ターミナルソフト）未接続時のバッファ詰まりによるブロック回避処理
- 各種のデバッグ用ログ出力オプションあり

- Periodic measurement and averaging of temperature and humidity, with uploading to Firebase Realtime Database
- Upload interval: 10 sec
- Time synchronization via NTP and timestamping of sensor data
- Operating and connection status indication via built-in RGB LED
- Non-blocking serial output handling when USB terminal software is disconnected
- Various debug log output options available

---

## 動作確認環境 / Dependencies

- MCU board    M5Stamp C3U
- Sensor    SHT31 (I2C: SDA=G21, SCL=G20)
- Arduino IDE    version 2.3.10
- ESP32 core library    version 3.3.12
- Firebase library    FirebaseClient 2.2.13
- FirebaseJson library    FirebaseJson 3.0.10

---

## License
Copyright (c) 2026 inteGN - MIT License  

