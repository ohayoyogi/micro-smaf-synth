# micro-smaf-synth

マイコン向けの小さなソフトウェアシンセサイザです。
MIDI 相当のイベントを入力に取り、16 ビット PCM を出力します。
Standard MIDI File、SMAF（.mmf）、MMAPI のトーン列は、読み込み時に 1 本のイベント列へ変換します。

ライセンスは MIT です。

## 状態

開発の段階 4 です（SMAF の読み込みを含む）。次のものがあります。

- 公開 API（`include/mss/mss.h`）、制御リング、再生の状態遷移（開始、停止、巻き戻し、ループ）。
- Standard MIDI File（フォーマット 0 と 1）のコンパイラ。時刻順の 1 本のイベント列にします。
- 2 または 4 オペレータの FM 音源。声の割り当て（上限に達したら最も静かな声を奪う）、サスティンペダル、チャンネルの音量とエクスプレッション。
- 音色の型 `mss_patch`、`mss_set_patch`、音色バンクの読み込み `mss_load_voices`（形式は `docs/voice-format.md`）。このプロジェクトが設計した 32 波形、TL、レート、4 オペレータの 6 接続を持ちます。GM の各プログラムには、このプロジェクトが設計した既定音色が入っています（`tools/gen_default_bank.py`）。
- AM（振幅変調）。オペレータの `am`（深さ 4 段階。1.5 dB から 12 dB）とパッチの `lfo`（周波数 4 段階）に従い、LFO の位相は発音ごとに 0 から始まります。dt は 2〜8 セントの微小なずれとして反映します。ビブラート（`vib`）は描画しません。
- `mss_play_tone`（読み込んだ曲とは別に 1 音を鳴らす）。
- MMAPI のトーン列（JSR-135 の ToneControl）のコンパイラ `mss_load_tone_seq`。TEMPO、RESOLUTION、ブロックの定義と再生（PLAY_BLOCK）、REPEAT、SET_VOLUME、休符を扱います。
  ノートはチャンネル 0 で、`mss_play_tone` と同じ音色（プログラム 80）、ベロシティ 127 で鳴ります。SET_VOLUME の v は CC 7 の v × 127 / 100 になり、既定の 100 は 127 です。
  時刻は先頭からの経過を毎回丸めて求めるので、丸めの誤差は積み重なりません。
  仕様に合わない列（VERSION 1 で始まらない、範囲外の値、閉じていないブロック、未定義のブロックの再生、ブロックの再帰、奇数長など）と、本体の途中に置いた TEMPO と RESOLUTION は `MSS_ERR_FORMAT` で拒否します。
  PLAY_BLOCK の入れ子は 8 段まで、展開後のイベントは 2^20 個までで、超えた列は `MSS_ERR_FORMAT` または `MSS_ERR_NOMEM` で拒否します。
- ドラム（チャンネル 10、GM のキー 35〜81）。このプロジェクトが合成したサンプルを、24 kHz（低域だけのキーは 12 kHz）の 4 ビット ADPCM にして持ちます（`tools/gen_default_drums.py`、`tools/pack_drum_pcm.py`。データは約 279 KiB）。16 フレームのブロックで描画し、クローズドとペダルのハイハットはオープンを止めます。
- SMAF（.mmf）のローダ。Handy Phone Standard（Format 0）と Mobile Standard（Format 1 の Huffman、Format 2）の Score Track を読み、Start Point と Stop Point を反映します。
- ホストで SMF を WAV にする `mss2wav` と、1 フレームあたりの処理時間を測る `mss_bench`。

- ループ。`mss_start(n)` は n 回、`-1` は `mss_stop()` まで繰り返します。ループの継ぎ目で時刻の端数を引き継ぐため、周期はずれません。継ぎ目では、鳴っている音をリリースへ移し（切らずに減衰させ）、チャンネルの状態（プログラム、ボリューム、エクスプレッション、サスティン）を既定値に戻します。曲の先頭のイベントが次の周回で再び設定します。
- ピッチベンド。チャンネルごとに保持し、鳴っている声にも反映します（ブロックの先頭で切り替わります）。ベンド幅の既定は ±2 半音で、RPN 0（CC 101/100 と CC 6/38、24 半音まで）で変えます。
- パン（CC 10）。`channels` が 2 のときだけ効きます。定電力で、左は √2·cos(π/2·pan/127)、右は √2·sin(π/2·pan/127) です。中央は左右とも等倍で、端では近い側が +3 dB、遠い側が無音になります。PCM Audio Track も同じ曲線です。ドラムはチャンネル 10 の位置に従います。リミッタのゲインは左右で共通です。
- 声の奪い方。空きがなければ、保持中の声より解放済みの声を、その中で最も静かな声を奪います。`mss_play_tone()` の声は、曲の声より後に奪います。
- リミッタ。ブロックのピークが 32000 を超えると、ゲインをすぐ下げ、約 140 ms の時定数で戻します（クリップを避けるため）。

`mss_caps()` は `MSS_CAP_MIDI | MSS_CAP_SMAF | MSS_CAP_TONE_SEQ | MSS_CAP_PATCH` を返します。

SMAF ローダの制限は次のとおりです。

- Mobile Standard に埋め込まれた FM 音色（Setup Data と Exclusive、64 個まで）（`43 79 07` の VM5 と `43 79 06` の MA-3 形式）を読みます。Bank Select MSB 124 の Program Change で選ばれ、それ以外は内蔵の GM 音色です。Handy Phone Standard の Exclusive は MA-2 形式の FM 音色（`43 03`）だけを読み、Bank Select と Program Change の組で選びます。PCM 音色は使いません。MSB 125 のドラム定義は、ノート番号で選びます。詳細は `docs/voice-format.md`。
- PCM Audio Track（`ATR` チャンク）の 4 ビット ADPCM モノラルを、最大 4 チャンネル、8 波形まで再生します。波形は `bulk` 領域の末尾に置き、その分だけイベントの上限が減ります。ボリューム、パン、エクスプレッションに従い、ゲート時間で波形を打ち切ります。それ以外の形式（PCM、ステレオ、4 ビット以外）は鳴らしません。
- `MTR` チャンク内の Stream PCM（`Mtsp` の `Mwa`。形式 0x20、モノラル、4 ビット ADPCM、標本化周波数は波形ごと）も、同じ再生経路で鳴らします。ノート番号 35 未満のノートが、番号 +1 の波形を鳴らします（SMAF の仕様は割り当てを実装依存とするため、これは推定です）。
- Handy Phone Standard のノートのベロシティは 127 です。
- モジュレーションは捨てます。Sub-sequence と Phrase の指定は無視します。
- 1 ファイルあたり Score Track は 4 本までで、読み込み中のスタックは約 8 KB 使います。
- Huffman 符号化（Format 1）の枝のビットと並び順は仮定で、Format 1 の実ファイルでは検証していません。
- CRC が一致しないファイルは `MSS_ERR_FORMAT` で拒否します。

## 設計の方針

- C11 で書きます。malloc、描画経路での浮動小数点、OS への依存はありません。
- メモリは呼び出し側が渡します。状態用の `fast` 領域（内蔵 RAM を想定）と、曲データや音色用の `bulk` 領域（外付け RAM でもよい）の 2 つです。
- 2 つのスレッドで使います。制御は 1 つのスレッド、`mss_render()` は別のスレッドから呼びます。制御の呼び出しは内部のリングに積まれ、次のブロックの先頭で反映されます。

## ビルドとテスト

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

AddressSanitizer と UBSan を有効にするには、`-DMSS_SANITIZE=ON` を付けます。`test_drum_range` は、ドラムの全キーを複数の出力周波数で鳴らし、フィルタの整数オーバーフローを UBSan で検出します。

SMF を WAV に変換するには、次のようにします。

```sh
build/mss2wav [--rate HZ] [--voices N] [--stereo] in.mid|in.mmf out.wav
```

`--stereo` を付けると、パンを反映した 2 チャンネルの WAV を書きます。

## 別のプロジェクトから使う

ライブラリのソースの一覧は、リポジトリ直下の `mss.mk` の `MSS_SOURCE_NAMES` の 1 行だけにあります。
`CMakeLists.txt` もこの行を読みます。
テスト `source_list` は、この一覧が `src/*.c` と一致することと、GNU make で `mss.mk` を読んだ結果を確かめます。

CMake の `add_subdirectory` で取り込むときは、ターゲット `mss::mss` にリンクします。
最上位のプロジェクトでないときは、テスト、ツール、インストール規則は既定で作られません（`MSS_BUILD_TESTS`、`MSS_BUILD_TOOLS`、`MSS_INSTALL` で変えられます）。

```cmake
add_subdirectory(path/to/micro-smaf-synth mss)
target_link_libraries(app PRIVATE mss::mss)
```

インストールしたものを `find_package` で使うときは、次のようにします。

```sh
cmake -S . -B build -DCMAKE_INSTALL_PREFIX=/opt/mss
cmake --build build
cmake --install build
```

```cmake
find_package(mss REQUIRED)   # CMAKE_PREFIX_PATH に /opt/mss を含める
target_link_libraries(app PRIVATE mss::mss)
```

GNU make では `mss.mk` を読み込みます。
`MSS_SOURCES`（ソースの絶対パス）、`MSS_INCLUDE_DIR`（`-I` に渡すディレクトリ）、`MSS_CFLAGS`（`-std=c11`）が定義されます。
`MSS_DIR` を省くと、`mss.mk` のあるディレクトリになります。

```make
MSS_DIR := path/to/micro-smaf-synth
include $(MSS_DIR)/mss.mk

CFLAGS += $(MSS_CFLAGS) -I$(MSS_INCLUDE_DIR)
SOURCES += $(MSS_SOURCES)
```

## ディレクトリ

| パス | 内容 |
|---|---|
| `include/mss/mss.h` | 公開 API |
| `mss.mk` | ライブラリのソースの一覧と、GNU make 用の変数 |
| `cmake/` | `mss.mk` から一覧を読む関数と、一覧を確かめるテスト |
| `src/` | 実装 |
| `tests/` | ホストで動くテスト |
| `tools/` | WAV 出力（`mss2wav.c`）、処理時間の測定（`mss_bench.c`）、表の生成（`gen_tables.py`、`gen_drum_table.py`）、埋め込み音色の実験用 .mmf（`gen_voice_probe.py`）、GM 音色の当てはめ用 .mmf（`gen_gm_probe.py`）、波形表の当てはめ（`refit_waves.py`）、ドラムの検査（`audit_drums.py`、範囲は `drum_spec.py`、測定は `measure_drums.py`）、ドラムのプローブ（`gen_drum_probe.py`、`gen_drum_mtr5_probe.py`）、.mmf のパート分離（`split_smaf_parts.py`）、ドラムの当てはめ（`fit_drums.py`。`fit_drum_trim.py` はキーごとの音量、`pack_drum_pcm.py` は PCM ドラムの変換。`--hiw` で高域の重みを変える、`drum_fit_lib.c`。`drum_band_compare.py` と `drum_lts_compare.py` は帯域ごとの差を比べる）、当てはめ（`slice_gm_probe.py`、`fit_voices.py`） |
| `examples/` | 配布用の .mmf（`canon-ringtone.mmf`、`canon-synthpop.mmf`、`canon-lofi.mmf`、`canon-game.mmf`、`canon-rock.mmf`。`tools/gen_canon_ringtone.py`、`tools/gen_canon_synthpop.py`、`tools/gen_canon_lofi.py`、`tools/gen_canon_game.py`、`tools/gen_canon_rock.py` の出力） |
| `docs/voice-format.md` | FM 音色の型、シリアル化形式、音色バンク、SMAF に埋め込まれた音色 |
| `docs/provenance.md` | 各ファイルの入力の記録 |
| `docs/design-notes.md` | 実装の選択の理由（プロファイル、ドラムのデータ量、音色の設計、RAM への配置など） |
| `tools/emu/` | Unicorn で M0+ / M33 のサイクル数を見積もるハーネス |

## ライセンス

MIT。詳細は `LICENSE` を参照してください。第三者のライセンスは `THIRD_PARTY_NOTICES.md` にあります。
