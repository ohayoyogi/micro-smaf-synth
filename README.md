# micro-smaf-synth

RP2040・RP2350・ESP32-S3 などのマイコン向けに設計した、軽量な FM＋ADPCM ソフトウェアシンセサイザです。  
Standard MIDI File（SMF）、SMAF（`.mmf`）、J2ME MMAPI の `ToneControl` トーン列を読み込み、16 ビット PCM を生成します。

- **C11 準拠・外部依存なし**: `malloc`、描画経路での浮動小数点演算、OS 依存がありません。
- **2 領域メモリ設計**: 描画ごとに触る状態は `fast`（内蔵 SRAM 向け）、曲データや音色は `bulk`（外付け RAM 可）に呼び出し側が配置します。
- **2 スレッド構成**: 制御スレッドと描画スレッド（`mss_render()`）を分離し、内部の SPSC コマンドリング経由で操作を反映します。
- **ライセンス**: MIT（[`LICENSE`](LICENSE) / 第三者表記は [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)）。

---

## すぐ試す（ホストで WAV に変換）

同梱のサンプル曲（`examples/*.mmf`）をビルドして WAV に書き出せます。

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure

# サンプル曲をステレオ WAV に変換
build/mss2wav --rate 24000 --stereo examples/canon-game.mmf canon-game.wav
```

AddressSanitizer / UBSan を有効にしてテストする場合は、`-DMSS_SANITIZE=ON` を付けてビルドします。

`mss2wav` のオプションは次のとおりです。

```sh
build/mss2wav [--rate HZ] [--voices N] [--stereo] [--profile FILE.mspf] in.mid|in.mmf out.wav
```

既定の音源は [虹雫 / Nijishizuku](profiles/README.md) です。旧内蔵音源に戻すには `--profile profiles/classic.mspf` を指定します。ドラムを含まない MSPF は内蔵ドラムを使うため、今回の切り替えでドラムの音も変わります。

C API では `mss_create()` 直後に Classic を `mss_profile_parse()` で読み、`mss_set_profile()` で設定します。[使用例と再生成手順](profiles/README.md#使用と再生成)も参照してください。

---

## できること

| 機能 | 対応内容 |
|---|---|
| **FM 音源** | 2 オペレータ（2 接続）／4 オペレータ（6 接続）、32 波形（矩形波・鋸歯波は 24 次高調波まで帯域制限）、GM 128 音色の既定バンク、音色差し替え（`mss_set_patch` / `mss_load_voices`） |
| **変調・表現** | AM（LFO 4 段階・深さ 4 段階）、デチューン（`dt`）、キースケール（KSL / KSR）、サスティンペダル（CC 64）、ボリューム（CC 7）、エクスプレッション（CC 11）、定電力パン（CC 10、ステレオ時）、ピッチベンド（既定 ±2 半音、RPN 0 で ±24 半音まで） |
| **ドラム** | MIDI チャンネル 10（GM キー 35〜81）。4 ビット ADPCM サンプル再生（全鍵 24 kHz、約 266 KiB）、ハイハットチョーク対応 |
| **Standard MIDI File** | Format 0 / 1、ランニングステータス、テンポ変更メタイベント（`FF 51`） |
| **SMAF（`.mmf`）** | Handy Phone Standard（Format 0）と Mobile Standard（Format 1 Huffman / Format 2）の Score Track、Start / Stop Point、埋め込み FM 音色（VM5 / MA-3 / MA-2、最大 64 個）、PCM Audio Track（`ATR`）および Stream PCM（`Mtsp` の `Mwa`）の 4 ビット ADPCM モノラル再生 |
| **MMAPI トーン列** | JSR-135 `ToneControl`（`mss_load_tone_seq`）。`VERSION 1`、`TEMPO`、`RESOLUTION`、`SET_VOLUME`、`REPEAT`、`BLOCK_START` / `BLOCK_END` / `PLAY_BLOCK`（入れ子 8 段・展開上限 2^20 ステップ）、休符 |
| **単音発音** | `mss_play_tone()` で再生中の曲とは独立した 1 音を発音（プログラム 80、声奪い時の優先度高） |
| **再生制御・出力保護** | 開始・停止・巻き戻し・回数指定／無限ループ（継ぎ目の端数時刻を引き継ぎ、チャンネル状態を初期化）、声奪い（解放済み・静かな声から優先）、フィードフォワードリミッタ（ピーク 32000 超過を抑え、時定数約 140 ms で復帰） |
| **プロファイル差し替え** | 波形・エンベロープ・音色バンク・ドラムサンプル・各種調整値を `mss_profile`（またはバイナリ `MSPF`）として実行時に差し替え可能 |

現在のビルドで `mss_caps()` は `MSS_CAP_MIDI | MSS_CAP_SMAF | MSS_CAP_TONE_SEQ | MSS_CAP_PATCH | MSS_CAP_PITCH_BEND` を返します。

### 主な制限事項

- **ビブラート / モジュレーション**: パッチの `vib` フィールドは保持・検証のみで音には反映しません。SMAF / SMF のモジュレーションも無視します。
- **SMAF の範囲**:
  - Score Track は 1 ファイルあたり最大 4 本まで。読み込み時に約 8 KiB のスタックを使います。
  - PCM 波形は 4 ビット ADPCM モノラルのみ対応（最大 4 チャンネル・8 波形）。非圧縮 PCM やステレオ波形は鳴らしません。
  - Stream PCM（`Mtsp` の `Mwa`、形式 `0x20`）は、仕様上割り当てが実装依存のため「チャンネル 10 のノート番号 35 未満 → 波形番号 `note + 1`」と推定して再生します。
  - Handy Phone Standard のノートベロシティは 127 固定です。Sub-sequence と Phrase 指定は無視します。
  - Huffman 符号化（Format 1）の枝ビットと並び順は仕様書からの仮定に基づいて実装しており、Format 1 の実ファイルでは未検証です。
  - CRC が一致しない `.mmf` ファイルは `MSS_ERR_FORMAT` で拒否します。
- **MMAPI トーン列の仕様**: チャンネル 0・プログラム 80・ベロシティ 127 で鳴り、`SET_VOLUME v` は CC 7 の `round(v * 127 / 100)`（既定 100 → 127）になります。先頭からの経過時間で毎回丸めるため誤差が蓄積しません。本体の途中に置いた `TEMPO` / `RESOLUTION` や仕様違反の列は `MSS_ERR_FORMAT` で拒否します。

---

## 最小の C 利用例

メモリは呼び出し側が 8 バイト境界で用意し、`mss_memory_needed()` で必要サイズを確認します。詳細は [`include/mss/mss.h`](include/mss/mss.h) を参照してください。

```c
#include "mss/mss.h"

static _Alignas(8) uint8_t fast_mem[16384];
static _Alignas(8) uint8_t bulk_mem[192 * 1024];
static int16_t pcm_buf[256 * 2];

int play_example(const uint8_t *song_data, size_t song_len)
{
    mss_config cfg = { .rate_hz = 24000, .channels = 2, .fm_voices = 16 };
    size_t fast_need, bulk_min;

    if (mss_memory_needed(&cfg, &fast_need, &bulk_min) != MSS_OK) {
        return -1;
    }
    if (fast_need > sizeof fast_mem || bulk_min > sizeof bulk_mem) {
        return -1;
    }

    mss_synth *s = mss_create(&cfg, fast_mem, sizeof fast_mem, bulk_mem, sizeof bulk_mem);
    if (!s || mss_load_smaf(s, song_data, song_len) != MSS_OK) {
        return -1;
    }

    mss_start(s, 1); /* 1 回再生（-1 で停止まで無限ループ） */
    while (!mss_finished(s)) {
        mss_render(s, pcm_buf, 256); /* 描画スレッド（またはオーディオ割り込み／タスク）から呼ぶ */
        /* pcm_buf を I2S / DAC 等へ出力 */
    }
    return 0;
}
```

### メモリ・データサイズの目安

| 項目 | サイズ目安 | 備考 |
|---|---|---|
| `fast` 領域（RAM） | 数 KiB（16 声構成） | 描画ループで毎回参照。`mss_memory_needed()` で正確な値を取得 |
| `bulk` 領域（RAM） | 最小約 11.2 KiB ＋ 曲データ | 音色表＋埋め込み音色枠＋展開済みイベント（8 B / イベント）＋ SMAF PCM 波形。実機サンプルでは 192 KiB を確保 |
| 読み込み時スタック | 約 8 KiB（SMAF 読み込み時） | マイコンのタスク／コアのスタックサイズ設定に注意 |
| 内蔵データ（Flash） | 約 305.7 KiB | Cortex-M33 向けの定数データ 313,036 バイト。旧内蔵は 324,831 バイト。[測定条件](docs/design-notes.md#フラッシュ使用量) |

---

## 別のプロジェクトから使う

ライブラリのソース一覧は、リポジトリ直下の [`mss.mk`](mss.mk) の `MSS_SOURCE_NAMES` に定義しています。`CMakeLists.txt` も同じ行を読み、CTest の `source_list` テストが `src/*.c` との一致を検証します。

### CMake（`add_subdirectory`）

別プロジェクトから取り込む場合、テスト・ツール・インストール規則は既定で無効です（`MSS_BUILD_TESTS`、`MSS_BUILD_TOOLS`、`MSS_INSTALL` で変更可能）。

```cmake
add_subdirectory(path/to/micro-smaf-synth mss)
target_link_libraries(app PRIVATE mss::mss)
```

### CMake（インストール＋`find_package`）

```sh
cmake -S . -B build -DCMAKE_INSTALL_PREFIX=/opt/mss
cmake --build build
cmake --install build
```

```cmake
find_package(mss REQUIRED) # CMAKE_PREFIX_PATH に /opt/mss を含める
target_link_libraries(app PRIVATE mss::mss)
```

### GNU make（`mss.mk`）

`mss.mk` を読み込むと、`MSS_SOURCES`（ソースの絶対パス）、`MSS_INCLUDE_DIR`（`-I` 用）、`MSS_CFLAGS`（`-std=c11`）が定義されます。`MSS_DIR` を省略すると `mss.mk` のあるディレクトリが使われます。

```make
MSS_DIR := path/to/micro-smaf-synth
include $(MSS_DIR)/mss.mk

CFLAGS  += $(MSS_CFLAGS) -I$(MSS_INCLUDE_DIR)
SOURCES += $(MSS_SOURCES)
```

---

## ドキュメント案内

| 目的 | ファイル |
|---|---|
| 公開 C API・スレッド契約・`MSPF` バイナリ形式 | [`include/mss/mss.h`](include/mss/mss.h) |
| FM 音色の構造・シリアル化・`MSVB` バンク・SMAF 埋め込み音色 | [`docs/voice-format.md`](docs/voice-format.md) |
| 設計の背景（プロファイル、音色設計と監査、帯域制限、RAM 配置など） | [`docs/design-notes.md`](docs/design-notes.md) |
| RP2040 / RP2350 / ESP32-S3 実機での計測・I2S 再生ファームウェア | [`firmware/README.md`](firmware/README.md) |
| 各コード・データ・サンプル曲の来歴（クリーンルーム記録） | [`docs/provenance.md`](docs/provenance.md) |
| 第三者ライセンス表記 | [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) |

---

## ディレクトリ構成

| パス | 役割 |
|---|---|
| `include/mss/mss.h` | 公開 C API ヘッダ |
| `src/` | ライブラリ本体（FM エンジン、SMF / SMAF / ToneControl ローダ、ADPCM、既定プロファイル・音色・ドラム） |
| `tests/` | ホスト向け単体テストおよびファザー（`tests/fuzz/`） |
| `examples/` | 配布用サンプル `.mmf` 5 曲（`canon-ringtone` / `canon-synthpop` / `canon-lofi` / `canon-game` / `canon-rock`） |
| `firmware/` | RP2040 / RP2350（Pico SDK）および ESP32-S3（ESP-IDF）向けベンチマーク・I2S プレイヤー |
| `docs/` | 音色仕様、設計メモ、来歴ドキュメント |
| `mss.mk` / `cmake/` | ビルド用ソース一覧定義と整合チェック |
| `tools/` | ホスト用ツール群（下表） |

### `tools/` の構成

| 分類 | 主なファイル |
|---|---|
| **ホスト変換・計測** | `mss2wav.c`（SMF / SMAF → WAV 変換）、`mss_bench.c`（ホスト処理時間計測）、`emu/`（Unicorn による Cortex-M0+ / M33 サイクル数見積り） |
| **内蔵データ生成** | `gen_builtin.py`（`--check` で照合）、`gen_default_profile.py`（共通表）、`gen_gm_bank.py`、`gen_tables.py`（基礎表） |
| **虹雫の生成・監査** | `gen_nijishizuku.py`、`nijishizuku_voices.py`、`audit_nijishizuku.py`、`audit_embedded.py` |
| **Classic の生成・監査** | `gen_classic.py`、`gen_classic_bank.py`、`gen_classic_drums.py`、`audit_bank.py`、`bank_spec.py`、`audit_drums.py`、`drum_spec.py` |
| **試聴・計測** | `audition_bank.py`、`gen_voice_probe.py`、`measure_drums.py` |
| **サンプル曲生成** | `gen_canon_ringtone.py`、`gen_canon_synthpop.py`、`gen_canon_lofi.py`、`gen_canon_game.py`、`gen_canon_rock.py`、`gen_canon_altrock.py` |

---

## ライセンス

MIT License。詳細は [`LICENSE`](LICENSE) および [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) を参照してください。
