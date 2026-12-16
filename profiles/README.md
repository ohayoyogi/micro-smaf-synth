# 星砂 / Hoshizuna

2000年代の携帯の小さなスピーカーで、着信の頭から旋律が分かる音を目指した追加音源です。既定音源はそのまま使えます。

[試聴曲「23:59」](../examples/hoshizuna.mmf) は同じ4小節を3回繰り返します。冒頭はオルゴールの合間に低いエレピが返事をします。6.91秒で角の丸い矩形波風のリードとリズム隊に交代し、13.82秒から弦とベルを重ねます。最後に3音の着信サインが残ります。

[試聴曲「05:12」](../examples/hoshizuna-dawn.mmf) は6/8拍子の着メロです。電子的なリードと笛が交互に旋律を奏でます。

## ホストでの試聴

リポジトリのルートから実行します。配布済みの MSPF を使うだけなら Python は不要です。

```sh
cmake -S . -B build
cmake --build build
build/mss2wav --rate 24000 --voices 16 --profile profiles/hoshizuna.mspf examples/hoshizuna.mmf star.wav
build/mss2wav --rate 24000 --voices 16 --stereo --profile profiles/hoshizuna.mspf examples/canon-game.mmf game.wav
```

同じ指定で別の曲も演奏できます。ファイル内で独自の音色や録音を指定したパートは、その音が優先されます。

## 組み込み

[hoshizuna.mspf](hoshizuna.mspf) は MSPF v4 です。読み取り可能なフラッシュに4バイト境界で配置し、再生中はデータとプロファイル構造体の両方を保持してください。既定音源もリンクする場合、その分に加えて 224,770 バイトの格納領域を使います。

```c
/* mss_create の直後、曲をロードする前に呼ぶ。profile は呼び出し側で保持。 */
int use_hoshizuna(mss_synth *s, const void *blob, size_t size, mss_profile *profile)
{
    int rc = mss_profile_parse(blob, size, profile);
    if (rc != MSS_OK) return rc;
    return mss_set_profile(s, profile);
}
```

## 音作りと再生成

- 既存の再生エンジンを使用。GM 128音色は新規にオペレータを設定しています。短い打音と残る音を別々に減衰させ、持続音には少し遅れて立ち上がる副音を重ねています。低音には小型スピーカーでも拾いやすい2倍音を加えました。
- 波形28は標準波形を55%残し、第2倍音を強調した波形を位相を合わせて45%混ぜています。Canon Game の約26秒から入る左右のエコーにも使われます。
- ベロシティによる音量カーブは FM が1.85乗、ドラムが1.65乗です。
- 打楽器は47キーとも数式と固定シードのノイズから合成し、4ビット ADPCM に変換。キックとスネアは強さで3段階に変化します。外部の録音や音色バンクは使用していません。
- 音色の音量調整には実際の C エンジンを使用。3つの音高で発音後300 ms の実効値と最も強い50 ms の実効値を測り、楽器群ごとの目標に合わせています。
- 音源・曲の生成スクリプトと生成物は本リポジトリの [MIT ライセンス](../LICENSE) で提供します。

Python 3、NumPy、SciPy、GCC を利用します。以下のコマンドは生成物を上書きします。

```sh
python3 tools/gen_hoshizuna.py profiles/hoshizuna.mspf
python3 tools/gen_hoshizuna_demo.py
```
