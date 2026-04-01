Loaded 2600000 rows
Horizon = 300 bước (10.0 phút)
Feature matrix: X=(2599691, 60), y=(2599691, 2)
Train: 2079752, Val: 519939

Huấn luyện Random Forest...

Metric          Temperature    CO2 (ppm)
MAE                   0.442         19.5
RMSE                  0.567         36.8

Top 15 features (temperature prediction):
  mean_temp                      0.9847
  max_temp                       0.0035
  min_temp                       0.0014
  max_co2_                       0.0013
  max_humi                       0.0008
  min_humi                       0.0008
  std_humi                       0.0006
  mean_humi                      0.0006
  std_co2_                       0.0005
  min_co2_                       0.0005
  mean_co2_                      0.0004
  t-1_temp                       0.0004
  t-1_humi                       0.0003
  t-10_humi                      0.0003
  std_temp                       0.0003

Model  → /content/rf_model.pkl
Scaler → /content/rf_scaler.pkl
Plot → /content/rf_predictions.png


2026-03-31 13:31:14.468653: I tensorflow/core/util/port.cc:153] oneDNN custom operations are on. You may see slightly different numerical results due to floating-point round-off errors from different computation orders. To turn them off, set the environment variable `TF_ENABLE_ONEDNN_OPTS=0`.
2026-03-31 13:31:14.488369: E external/local_xla/xla/stream_executor/cuda/cuda_fft.cc:467] Unable to register cuFFT factory: Attempting to register factory for plugin cuFFT when one has already been registered
WARNING: All log messages before absl::InitializeLog() is called are written to STDERR
E0000 00:00:1774963874.510950   44142 cuda_dnn.cc:8579] Unable to register cuDNN factory: Attempting to register factory for plugin cuDNN when one has already been registered
E0000 00:00:1774963874.518239   44142 cuda_blas.cc:1407] Unable to register cuBLAS factory: Attempting to register factory for plugin cuBLAS when one has already been registered
W0000 00:00:1774963874.536115   44142 computation_placer.cc:177] computation placer already registered. Please check linkage and avoid linking the same target more than once.
W0000 00:00:1774963874.536161   44142 computation_placer.cc:177] computation placer already registered. Please check linkage and avoid linking the same target more than once.
W0000 00:00:1774963874.536164   44142 computation_placer.cc:177] computation placer already registered. Please check linkage and avoid linking the same target more than once.
W0000 00:00:1774963874.536167   44142 computation_placer.cc:177] computation placer already registered. Please check linkage and avoid linking the same target more than once.
2026-03-31 13:31:14.541109: I tensorflow/core/platform/cpu_feature_guard.cc:210] This TensorFlow binary is optimized to use available CPU instructions in performance-critical operations.
To enable the following instructions: AVX2 AVX512F AVX512_VNNI FMA, in other operations, rebuild TensorFlow with the appropriate compiler flags.
Loaded 2600000 rows từ /content/sensor_data.csv
Horizon = 300 bước (600s = 10.0 phút)
Sequences: X=(2599691, 10, 4), y=(2599691, 2)
Train: 2079752, Val: 519939
2026-03-31 13:31:29.882038: W tensorflow/core/common_runtime/gpu/gpu_bfc_allocator.cc:47] Overriding orig_value setting because the TF_FORCE_GPU_ALLOW_GROWTH environment variable is set. Original config value was 0.
I0000 00:00:1774963889.884682   44142 gpu_device.cc:2019] Created device /job:localhost/replica:0/task:0/device:GPU:0 with 20833 MB memory:  -> device: 0, name: NVIDIA L4, pci bus id: 0000:00:03.0, compute capability: 8.9
Model: "functional"
┏━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━┓
┃ Layer (type)                    ┃ Output Shape           ┃       Param # ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━┩
│ sensor_window (InputLayer)      │ (None, 10, 4)          │             0 │
├─────────────────────────────────┼────────────────────────┼───────────────┤
│ lstm1 (LSTM)                    │ (None, 64)             │        17,664 │
├─────────────────────────────────┼────────────────────────┼───────────────┤
│ dropout (Dropout)               │ (None, 64)             │             0 │
├─────────────────────────────────┼────────────────────────┼───────────────┤
│ dense1 (Dense)                  │ (None, 32)             │         2,080 │
├─────────────────────────────────┼────────────────────────┼───────────────┤
│ output (Dense)                  │ (None, 2)              │            66 │
└─────────────────────────────────┴────────────────────────┴───────────────┘
 Total params: 19,810 (77.38 KB)
 Trainable params: 19,810 (77.38 KB)
 Non-trainable params: 0 (0.00 B)
Epoch 1/30
I0000 00:00:1774963893.732775   44293 cuda_dnn.cc:529] Loaded cuDNN version 91002
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 169s 5ms/step - loss: 5.8747e-05 - mae: 0.0036 - val_loss: 1.8570e-05 - val_mae: 0.0028 - learning_rate: 0.0010
Epoch 2/30
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 164s 5ms/step - loss: 2.1767e-05 - mae: 0.0030 - val_loss: 1.8071e-05 - val_mae: 0.0028 - learning_rate: 0.0010
Epoch 3/30
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 164s 5ms/step - loss: 2.0697e-05 - mae: 0.0029 - val_loss: 2.1170e-05 - val_mae: 0.0033 - learning_rate: 0.0010
Epoch 4/30
32487/32497 ━━━━━━━━━━━━━━━━━━━━ 0s 4ms/step - loss: 2.0274e-05 - mae: 0.0028
Epoch 4: ReduceLROnPlateau reducing learning rate to 0.0005000000237487257.
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 164s 5ms/step - loss: 2.0201e-05 - mae: 0.0028 - val_loss: 2.6577e-05 - val_mae: 0.0037 - learning_rate: 0.0010
Epoch 5/30
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 163s 5ms/step - loss: 1.9333e-05 - mae: 0.0027 - val_loss: 3.6325e-05 - val_mae: 0.0044 - learning_rate: 5.0000e-04
Epoch 6/30
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 163s 5ms/step - loss: 1.9132e-05 - mae: 0.0027 - val_loss: 3.6779e-05 - val_mae: 0.0044 - learning_rate: 5.0000e-04
Epoch 7/30
32493/32497 ━━━━━━━━━━━━━━━━━━━━ 0s 4ms/step - loss: 1.9095e-05 - mae: 0.0027
Epoch 7: ReduceLROnPlateau reducing learning rate to 0.0002500000118743628.
32497/32497 ━━━━━━━━━━━━━━━━━━━━ 163s 5ms/step - loss: 1.9047e-05 - mae: 0.0027 - val_loss: 3.2241e-05 - val_mae: 0.0042 - learning_rate: 5.0000e-04
Epoch 7: early stopping
Restoring model weights from the end of the best epoch: 2.
WARNING:absl:You are saving your model as an HDF5 file via `model.save()` or `keras.saving.save_model(model)`. This file format is considered legacy. We recommend using instead the native Keras format, e.g. `model.save('my_model.keras')` or `keras.saving.save_model(model, 'my_model.keras')`. 

Model saved → /content/model.h5
Val Loss (MSE): 0.000018
Val MAE:        0.002819
Training curve → /content/training_curve.png

Sample predictions (denormalized):
   Pred Temp     True Temp    Pred CO2    True CO2
       27.44         27.80         417         444
       27.44         27.80         418         444
       27.45         27.80         419         444
       27.45         27.80         420         444
       27.46         27.80         421         444
