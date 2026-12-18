# cloud_bridge_gps_logger

## 内容 / Contents
- `cloud_bridge_gps_logger` :  
UART入力付きGNSSデータロガー / GNSS data logger with UART input  
使用したボード： XIAO ESP32S3 / Applied board: XIAO ESP32S3  
Blog:  https://inte-gonext.hatenablog.com/entry/2026/10/23/104821  

- `atmobase` :  
気温・湿度ログ用サブセット / Temperature and humidity logging subset  
使用したボード： M5StampC3U / Applied board: M5StampC3U  
使用したセンサー： SENSIRION SHT31 / Applied sensor: SENSIRION SHT31  

- `raw_downloader` :  
GNSSデータロガー専用Firebaseダウンローダー / Dedicated Firebase downloader for the GNSS data logger  
確認した環境： Windows 11, Python 3.14.7 / Tested environment: Windows 11, Python 3.14.7  

---
## 参考 / references

回路図、パターン図 / schematic and PCB layout  
<img src="docs/images/schematic.png" width="600px">  
<img src="docs/images/pcb_f.png" width="540px">  
<img src="docs/images/pcb_b.png" width="540px">  
<br>
基板の写真 / PCB photos  
<img src="docs/images/pcb_photo1.jpg" width="600px">  
<img src="docs/images/pcb_photo2.jpg" width="600px">  
<br>
構成 / architecture  
<img src="docs/images/architecture.png" width="526px">  
<br>

---

## License
Copyright (c) 2026 inteGN - MIT License  
The schematic and PCB layout included in this repository are provided under the MIT License, equivalent to the terms applied to the software.  

