# 来歴

このリポジトリのコードは自作で、MIT で公開します。
他のプロジェクトのソースコードはコピーしていません。

音色、波形、エンベロープの表、ドラムのサンプルは、このプロジェクトが設計または合成したものです。
ほかの機器の録音、測定、表、サンプルからは取っていません。値のすべてが、次の生成器の中にあります。

## データ

| ファイル | 生成器と入力 |
|---|---|
| `src/tables.c` | `tools/gen_tables.py`。正弦、A4 = 440 Hz の平均律、TL（1 段 0.75 dB）、`trim`、ピッチベンドを、式から計算する |
| `src/profile_default.c` | `tools/gen_default_profile.py`。波形（正弦、半波整流、全波整流、4 分の 1 周期のパルス、倍速の半波と全波、矩形、鋸歯と、その加工。矩形と鋸歯は高調波を 24 本に制限し、Lanczos の係数でリップルを抑える）、エンベロープの時間（1.8 倍ずつの等比）、サスティン（3 dB 刻み）、ベロシティ（v^2 と v^1.5）、キースケール（1.5、3、6 dB/oct）、LFO、AM、デチューン、各種の利得。値はこのプロジェクトの設計 |
| `src/gm_bank.c` | `tools/gen_default_bank.py` の出力を `tools/gen_gm_bank.py` が C にしたもの。128 個の GM 音色を、FM 合成の一般的な作り方（撥弦は減衰する変調器、オルガンは倍音の積み重ね、ストリングスと PAD はデチューンした 2 組、など）で設計し、`trim` で音量をそろえた |
| `src/drum_pcm_data.inc`、`drum_pcm_idx.inc`、`drum_pcm_rate.inc` | `tools/gen_default_drums.py` が合成したサンプル（ピッチの掃引、濾過したノイズ、非整数倍の部分音）を、`tools/pack_drum_pcm.py` が 24 kHz（低域だけのキーは 12 kHz）の 4 ビット ADPCM にしたもの。ADPCM の方式は `src/pcm.c` と同じ。プロファイルのブロックにドラムのブロックを入れると、これを差し替えられる（`mss_profile` の `drum_pcm`、`drum_idx`、`drum_rate_hz`、鍵ごとの音量 `drum_key_gain_q10`、飽和の水準 `drum_clip`） |

`profiles/nijishizuku.mspf`（虹雫）は `tools/gen_nijishizuku.py` で設計・合成した MSPF v4 です。波形、時間表、FM のベロシティ曲線、変調、出力利得、旧形式を含む共通設定は `tools/gen_default_profile.py` の `tables()` を使用します。GM 128 音色は虹雫の既存の設計をもとに `tools/nijishizuku_voices.py` で波形とオペレータ構成を選び直しました。ドラム 47 鍵は周波数を掃引する発振器と鍵別の固定シードのノイズから作り、`pack_drum_pcm.py` で ADPCM 化しました。ドラム専用の利得とベロシティ曲線は虹雫の生成器で設定します。音量測定と埋め込み音色の互換検査にはこのプロジェクトの C エンジンと自作の単音テストを使います。実機のデータ、測定値、録音、外部の音色バンクや曲は入力にしていません。

## コード

| ファイル | 入力 |
|---|---|
| `src/smf.c` | Standard MIDI File 1.0 の公開されている形式（ヘッダ、トラック、可変長数値、ランニングステータス、テンポのメタイベント） |
| `src/engine.c` | 4 オペレータまでの位相変調の一般的な方式。アルゴリズムごとに特殊化した描画ループは自作。チャンネルの音量とエクスプレッションは、MIDI の一般的な慣習に従い 2 乗で掛ける。パンは定電力（中央は左右とも等倍、端では近い側が +3 dB）。リミッタは自作。変調の深さ（変調器の満振幅で位相 8π）とフィードバックの倍率は設計値で、プロファイルの項目（`pm_shift`、`fb_shift`）にある。SMAF Mobile Standard で鳴っている鍵への Note On を無視する規則は、プロファイルの項目 `held_note` で、既定は無効 |
| `src/drum.c` | サンプルの再生（ADPCM の復号、線形補間、2 ms のフェード、チョーク）。クローズドとペダルのハイハットがオープンを止める規則は、GM の一般的な慣習 |
| `src/tone.c` | JSR-135 の ToneControl の仕様（MIDP 2.0 の公開されている記述） |
| `src/smaf.c` | 『Synthetic music Mobile Application Format Ver.3.05』の記述だけ（ファイル構造、CRC、Score Track、PCM Audio Track、タイムベース、Handy Phone Standard と Mobile Standard のイベント、Huffman 表、Start Point と Stop Point、付録 9.4 の標準音色マップ）。音色の選択規則は仕様からの推定。Apache 2.0 のコードは読んでおらず、参照していない |
| `src/embedded.c` | but80/go-smaf（MIT、Copyright (c) 2018 but80。`voice/vm35fm.go`、`chunk/mmmg_exvo.go`）にある Exclusive のヘッダ形式と VM5 音色のビット配置、アルゴリズム表。コードは自作で、ビット配置と接続の対応だけを取り入れた。MA-2 音色（`43 03`）のビット配置も同じファイルによる。ライセンス文は `THIRD_PARTY_NOTICES.md` に保存した。選択の規則は仕様からの推定 |
| `src/pcm.c`、`src/smaf.c` の ATR 処理 | 仕様書 §4.5（PCM Audio Track のチャンク構成、WaveType、タイムベース、Atsq のイベント、音量とパンの式）と、Yamaha が公開している ADPCM の方式（ステップ表、差分の計算）。4 ビットの並び順は下位ニブルが先で、ステップの調整値 57、57、57、57、77、102、128、153（64 を 1 とする）を、256 を 1 とする整数 230、230、230、230、307、409、512、614 にした。ゲート時間による打ち切りとチャンネルの利得（約 0.33）は設計値。Apache 2.0 のコードは読んでおらず、参照していない。`Mtsp` の `Mwa`（形式 0x20）は、仕様が割り当てを実装依存とするため、ノート番号 + 1 の波形を鳴らす推定で実装した |
| `tests/test_smaf.c` | 上と同じ仕様書から書いた SMAF の組み立て処理（CRC 計算を含む）。実在のファイルは使っていない |

仕様書が定めていない次の点は、仮定で実装した。

- Huffman 符号化（Format 1）の枝のビット、ビットの並び順、符号データの境界。0 を第 1 の子、上位ビットから先頭、符号データは Huffman 表の直後から始める。
- Handy Phone Standard のノートのベロシティは 127 とする。
- 埋め込み音色のうち、MSB 125 のドラム定義は、チャンネルの Bank Select と DrumKey が一致したときに使う。

## 曲とツール

| ファイル | 入力 |
|---|---|
| `tools/gen_voice_probe.py` | 自作。SMAF の書き出しと、埋め込み音色の各フィールドを調べる実験用の .mmf。Exclusive の形式は `src/embedded.c` の行と同じ |
| `tools/gen_canon_ringtone.py`、`examples/canon-ringtone.mmf` | パッヘルベルのカノン（パブリックドメインの作品）の低音進行と 3 声部の音型を元にした、着信メロディ風の編曲。コード進行と音型の数列は自作のスクリプトに書いてあり、ほかの楽譜や MIDI データは使っていない。.mmf はスクリプトの出力で、MIT で配布する |
| `tools/gen_canon_synthpop.py`、`examples/canon-synthpop.mmf` | 上と同じ元（パッヘルベルのカノン）のシンセポップ編曲。コード進行と音型は `gen_canon_ringtone.py` と共通で、リズム、ベース、和音の刻み、構成は自作のスクリプトに書いてある。.mmf はスクリプトの出力で、MIT で配布する |
| `tools/gen_canon_lofi.py`、`examples/canon-lofi.mmf` | 上と同じ元のローファイ編曲。コード進行と音型は `gen_canon_ringtone.py` と共通。テンポ約 72 BPM、スウィング、固定シードのタイミングとベロシティの揺らぎ、7 度を足した分散和音、リムショットとハイハットの控えめなパターン、ピッチベンドによるゆっくりした音程の揺れは自作のスクリプトに書いてある。.mmf はスクリプトの出力で、MIT で配布する |
| `tools/gen_canon_game.py`、`examples/canon-game.mmf` | 上と同じ元のゲーム音楽風の編曲。コード進行と音型は `gen_canon_ringtone.py` と共通。16 分音符の旋律、構成、ドラム、パンとエクスプレッションとピッチベンドの動き、サスティンペダルの使い方は自作のスクリプトに書いてある。埋め込みの FM 音色 11 個（矩形波リード、FM ベル、エレクトリックピアノ、FM ベース、三角波ベース、パッドなど）のパラメータも自作で、ほかの音色データは使っていない。.mmf はスクリプトの出力で、MIT で配布する |
| `tools/gen_canon_rock.py`、`examples/canon-rock.mmf` | 上と同じ元のロック編曲。コード進行と音型は `gen_canon_ringtone.py` と共有する。2 本のディストーション系ギターとベースが 1 小節目から 8 分音符ごとにコードの根音を同時に鳴らす 3 ピースバンドの編成（イントロとヴァースはパームミュート、サビは開放）と、8 ビートのドラム、音型に装飾（装飾音、ハンマリングオン、下降のラン）を入れたリード、4 周目のギターソロ（ベンドとトリル）の組み立ては、このファイルで書いた。利用者の依頼による |
| `tools/gen_canon_altrock.py` | 上と同じ元のオルタナティブロック編曲（配布用 `.mmf` には含めない生成スクリプト）。コード進行と音型は `gen_canon_ringtone.py` と共有し、2 つのテンポ／アレンジ変種（`a` / `b`）のグルーヴ、ボイシング、ベースライン、ドラムパターン、構成は自作のスクリプトに書いてある |
| `tools/gen_default_*.py`、`tools/audition_bank.py`、`tools/audit_bank.py`、`tools/bank_spec.py`、`tools/bank_voices.py`、`tools/fm_patch.py` | 自作。上のデータの生成器、聴くための MIDI の書き出し、音色バンクの測定と目標との照合、128 音色それぞれの目標（`bank_spec.py`）、オペレータ単位で書いた音色（`bank_voices.py`） |
| `tools/pack_drum_pcm.py`、`tools/audit_drums.py`、`tools/drum_spec.py`、`tools/measure_drums.py`、`tools/profile_lib.py`、`tools/mss2wav.c`、`tools/mss_bench.c`、`tools/emu/` | 自作 |
