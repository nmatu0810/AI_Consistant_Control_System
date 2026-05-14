"""
[OBSOLETE - ESP32 ESP-IDF]

File này không còn cần thiết kể từ khi chuyển sang ESP32 + ESP-IDF.

ESP-IDF tích hợp sẵn FreeRTOS — không cần extra_script để thêm FreeRTOS source.
PlatformIO với framework=espidf tự động link toàn bộ FreeRTOS components.

Xóa dòng 'extra_scripts = pre:freertos_middleware.py' trong platformio.ini nếu cần.
"""
