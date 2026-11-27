# 実機での処理時間の測定

`mss_bench` は、埋め込んだ SMF と SMAF を 22.05 kHz、モノラル、16 声で 1 回ずつ再生します。
再生はコアが許す限り速く進め、実時間に対する割合を USB シリアルへ出力します。
出力する項目は、読み込み時間、全体の描画時間（実時間に対する割合）、256 フレームの呼び出しのうち最悪の 1 回です。

## RP2040 / RP2350

Pico SDK 2.x と `arm-none-eabi-gcc` が必要です。

```sh
cmake -S firmware/pico -B build-pico -DPICO_SDK_PATH=$HOME/pico-sdk \
      -DPICO_PLATFORM=rp2350 -DPICO_BOARD=pico2 \
      "-DMSS_SONGS=a.mmf;b.mid"
cmake --build build-pico
```

`build-pico/mss_bench.uf2` を、BOOTSEL で接続したボードへ書き込みます。
USB シリアルを開くと結果が出ます。何かキーを押すと、もう一度測ります。
RP2040 では `-DPICO_PLATFORM=rp2040 -DPICO_BOARD=pico` にします。
クロックを変えるには `-DFW_SYS_KHZ=` を指定します。

## ESP32-S3

ESP-IDF 5.3 の Docker イメージでビルドします。曲のディレクトリは `/songs` に読み取り専用で渡します。

```sh
docker run --rm -u $(id -u):$(id -g) -e HOME=/tmp -v $PWD:/work -v /path/to/songs:/songs:ro \
    -v $PWD/build-esp:/build -w /work/firmware/esp32s3 espressif/idf:release-v5.3 \
    bash -c "idf.py -B /build set-target esp32s3 && idf.py -B /build '-DMSS_SONGS=/songs/a.mmf;/songs/b.mid' build"
```

`build-esp/` の `flash_args` から、ブートローダとパーティション表を含む 1 つのイメージを作れます。

```sh
python -m esptool --chip esp32s3 merge_bin -o mss_bench_esp32s3.bin @flash_args
python -m esptool --chip esp32s3 write_flash 0x0 mss_bench_esp32s3.bin
```

`merge_bin` は `build-esp/` の中で実行します。結果は USB Serial/JTAG のポートに出ます。ボードがシリアルポートとして見えないときは、BOOT ボタンを押したまま接続します。
曲データの置き場（`bulk` 領域、192 KB）は、PSRAM があればそこに、なければ内蔵 RAM に確保します。
