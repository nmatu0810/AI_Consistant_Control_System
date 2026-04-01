@echo off
echo ===================================================
echo CHẠY TRAINING AI TRÊN DATASET 1.2 TRIỆU ROW
echo ===================================================

echo [1/2] Đang train Random Forest (Baseline)...
call .\venv\Scripts\python.exe tools\training\train_rf.py --data tools\training\data\processed\sensor_data.csv

echo ---------------------------------------------------
echo [2/2] Đang train LSTM (Mô hình chính Edge AI)...
call .\venv\Scripts\python.exe tools\training\train_lstm.py --data tools\training\data\processed\sensor_data.csv

echo ---------------------------------------------------
echo KIỂM TRA MÔ HÌNH ĐẦU RA:
dir src\edge_gateway\models\model.h5
dir tools\training\data\rf_model.pkl

echo ===================================================
echo HOÀN TẤT QUÁ TRÌNH HUẤN LUYỆN!
pause
