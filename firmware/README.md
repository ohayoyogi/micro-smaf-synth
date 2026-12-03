# 実機ファームウェア（計測・I2S 再生）

`firmware/` には、RP2040 / RP2350（Pico SDK）と ESP32-S3（ESP-IDF）向けに 2 種類のファームウェアが入っています。

| アプリ | 目的 | 出力 |
|---|---|---|
| **`mss_bench`**（ベンチマーク） | 埋め込んだ SMF / SMAF を 22.05 kHz・モノラル・16 声で最高速描画し、実時間比を計測 | USB シリアル（音は出さない） |
| **`mss_player`**（I2S プレイヤー） | 埋め込んだ曲を I2S DAC / アンプ（MAX98357A 等）からループ再生しつつ、処理負荷を報告 | I2S 音声 ＋ USB シリアル |

`mss_bench` は、曲ごとに読み込み時間、全体描画時間（実時間に対する割合）、256 フレーム呼び出しの最悪値を出力します。  
`mss_player` は起動直後に配線確認用の 440 Hz テストトーンを鳴らした後、埋め込んだ曲を順に再生します。

---

## RP2040 / RP2350（Pico SDK）

Pico SDK 2.x と `arm-none-eabi-gcc` が必要です。ビルドすると `mss_bench.uf2` と `mss_player.uf2` の両方が生成されます。

### ビルドと書き込み

```sh
# RP2350（Pico 2）の例
cmake -S firmware/pico -B build-pico \
      -DPICO_SDK_PATH=$HOME/pico-sdk \
      -DPICO_PLATFORM=rp2350 -DPICO_BOARD=pico2 \
      "-DMSS_SONGS=$PWD/examples/canon-game.mmf;$PWD/examples/canon-rock.mmf"
cmake --build build-pico
```

RP2040 の場合は `-DPICO_PLATFORM=rp2040 -DPICO_BOARD=pico`（Waveshare RP2040-Zero 等は対応するボード名）を指定します。  
BOOTSEL で接続したボードに `build-pico/mss_bench.uf2` または `build-pico/mss_player.uf2` を書き込みます。

- `mss_bench`: USB シリアルを開くと計測結果が表示されます。何かキーを押すと再計測します。
- `mss_player`: PIO I2S ＋ DMA リング（4 チャンク × 256 フレーム）を使い、Core 1 で描画します。

### 主なビルドオプション（Pico）

| オプション | 既定値 | 内容 |
|---|---|---|
| `MSS_SONGS` | 空 | 埋め込む `.mmf` / `.mid` のセミコロン区切りリスト |
| `MSS_RAM` | 空（Flash） | `data`: テーブルを SRAM に配置（`-DMSS_RAM_DATA`）<br>`all`: テーブルと描画ループを SRAM に配置（`-DMSS_RAM_DATA -DMSS_RAM_CODE`） |
| `FW_SYS_KHZ` | 空（SDK 既定） | システムクロック（kHz）。`player` で 133 MHz 超を指定時は自動で昇圧 |
| `MSS_RATE` | `24000` | `mss_player` の出力サンプリング周波数（Hz） |
| `MSS_CHANNELS` | `1` | `mss_player` の描画チャンネル数（`1`: モノラル描画を左右に出力、`2`: ステレオ描画） |
| `MSS_LEVEL_SHIFT` | `0` | `mss_player` の出力右シフト量（`1` で −6 dB） |
| `MSS_PIN_BCLK` | `4`（GP4） | I2S BCLK ピン。**LRCLK は PIO side-set の制約により自動で `BCLK + 1`（既定 GP5）** |
| `MSS_PIN_DIN` | `6`（GP6） | I2S DIN（データ出力）ピン |

---

## ESP32-S3（ESP-IDF）

ESP-IDF 5.3 の Docker イメージでビルドできます。曲ディレクトリは `/songs` に読み取り専用でマウントします。  
`-DMSS_APP=bench`（既定）でベンチマーク、`-DMSS_APP=player` で I2S プレイヤー（48 kHz・ステレオ・16 声、Core 1 固定 FreeRTOS タスク）になります。

### ビルド

```sh
# ベンチマーク（既定: MSS_APP=bench）
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp \
    -v $PWD:/work -v /path/to/songs:/songs:ro -v $PWD/build-esp:/build \
    -w /work/firmware/esp32s3 espressif/idf:release-v5.3 \
    bash -c "idf.py -B /build set-target esp32s3 && idf.py -B /build '-DMSS_SONGS=/songs/a.mmf;/songs/b.mid' build"

# I2S プレイヤー（MSS_APP=player）
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp \
    -v $PWD:/work -v /path/to/songs:/songs:ro -v $PWD/build-esp-player:/build \
    -w /work/firmware/esp32s3 espressif/idf:release-v5.3 \
    bash -c "idf.py -B /build set-target esp32s3 && idf.py -B /build -DMSS_APP=player '-DMSS_SONGS=/songs/a.mmf;/songs/b.mid' build"
```

### 結合イメージの作成と書き込み

`build-esp/` ディレクトリ内で `flash_args` を使って 1 ファイルにまとめ、`esptool` で書き込みます。

```sh
cd build-esp
python -m esptool --chip esp32s3 merge_bin -o mss_esp32s3.bin @flash_args
python -m esptool --chip esp32s3 write_flash 0x0 mss_esp32s3.bin
```

- 出力は USB Serial/JTAG ポートに出ます。シリアルポートが見えない場合は BOOT ボタンを押したまま接続してください。
- `bulk` 領域（192 KiB）は PSRAM があれば PSRAM に、なければ内蔵 RAM に確保します。

### I2S ピン配置（既定）

| 信号 | Pico (`mss_player`) | ESP32-S3 (`MSS_APP=player`) |
|---|---|---|
| BCLK | GP4（`MSS_PIN_BCLK`） | GPIO 4（`MSS_PIN_BCLK`） |
| LRC / WS | GP5（`MSS_PIN_BCLK + 1` 固定） | GPIO 5（`MSS_PIN_LRC`） |
| DIN / DOUT | GP6（`MSS_PIN_DIN`） | GPIO 6（`MSS_PIN_DIN`） |

※ESP32-S3 側のピン番号やサンプリング周波数（既定 48 kHz）を変える場合は、`firmware/esp32s3/main/player.c` の `#ifndef` マクロをコンパイル定義またはソースで指定します。
