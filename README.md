# Riichi Mahjong Hand Recognition and Scoring

## Download

[Windows EXE and Linux AppImage](https://github.com/mlqmn/LUCK-man/releases/latest). Both packages include the trained tile detector and run on x86-64. On Linux, use `chmod +x LUCK-man-x86_64.AppImage` before launching.


The desktop application and CLI analyze Japanese Mahjong hands for Yonma (四麻, four players) and Sanma (三麻, three players). Load a hand photo or enter tile notation to check agari (和了), see yaku (役) and payments, or find shanten (向聴) and tenpai (聴牌) waits.

## Desktop app

From the project directory, install the desktop extra and launch the app. Python 3.12 is a suitable starting point for an environment that will also use the vision extra.

```powershell
python -m pip install -e ".[gui]"
python -m riichi gui
```

1. Enter the hand in **Tiles (editable)**, or choose **Upload photo** to open a local image. Crop the photo to one horizontal row of tiles outside declared melds.
2. For photo detection, install `.[gui,vision]` and choose the included [`models/riichi-foto.pt`](models/riichi-foto.pt) checkpoint with **Select weights**. Set confidence to `0.30`. **Detect tiles** fills the tile field in left-to-right order and draws the original detections on the photo. Correct, add, or remove tile codes in the field to update the analysis.
3. For a complete hand, include the claimed tile in the hand, enter its code under **Winning tile**, and choose **Ron (ロン)** or **Tsumo (ツモ)**. Leave this field blank to analyze readiness without a specific claim.
4. Set the game format and winds under **Game**. Enter dora and other bonuses under **Dora and counters**. Choose Pao and local yaku under **Rules and yaku**. The result updates as you edit. **Analyze hand** recalculates immediately.

The included YOLO11n checkpoint can be used locally without downloading additional model weights. A photo can also be opened for manual transcription.

## Tile notation

| Example | Meaning |
| --- | --- |
| `123m` | Characters, manzu (萬子) |
| `456p` | Circles, pinzu (筒子) |
| `789s` | Bamboo, souzu (索子) |
| `1234z` | East, South, West, North, ton (東), nan (南), shaa (西), pei (北) |
| `567z` | White, green, red dragons, haku (白), hatsu (發), chun (中) |
| `0m`, `0p`, `0s` | Red five in that suit, aka dora (赤ドラ) |

Use `chi:123m` for a called sequence, `pon:555z` for a called triplet, `kan:9999s` for an open quad, and `ankan:9999s` for a closed quad. Separate melds with commas in the GUI or repeat `--meld` in the CLI. Enter tiles outside declared melds in the hand field. Subtract three from the allowed 13 or 14 tiles for each declared meld, including a kan.

The **Dora input format** selects either physical indicators or actual bonus tile types. For example, a `4p` indicator and the direct dora tile type `5p` both award bonus han for each `5p` or `0p` in the hand. Enter each revealed indicator separately, including repeats. Ura dora applies with a riichi declaration and the ura-dora rule enabled.

## Scoring and readiness

- The scoring engine recognizes standard shapes, seven pairs (chiitoitsu, 七対子), and thirteen orphans (kokushi musou, 国士無双). Valid claims show han, fu, yaku, limits, player payments, honba, and the riichi pot. A complete shape without qualifying yaku shows the readiness of the hand before the claim. [MahjongRepository engine](https://pypi.org/project/mahjong/2.3.0/)
- Shanten `0` is tenpai and `-1` is a complete shape. A 13-tile tenpai hand shows structural waits. A 14-tile hand in progress shows the discards with the best shanten and their waits when applicable. The unseen-copy count subtracts the entered hand, declared melds, extracted North tiles, and explicit indicators. Other players' tiles and discards are unknown.
- Sanma uses `1m` and `9m` from manzu, North extraction (nuki dora, 抜きドラ), two tsumo payers, and 200 points per honba on ron. Yonma uses 300 points per honba on ron. Each tsumo opponent pays 100 points per honba in both formats. [Tenhou Sanma rules](https://riichi.wiki/Tenhou_rules#Three-player_rules)
- Open tanyao, red five bonuses, ura dora, counted yakuman, and Pao start enabled. Kiriage mangan, double-yakuman variants, and local yaku start disabled. Local switches cover Daisharin (大車輪), its character and bamboo variants, Daichisei (大七星), and Renhou (人和) at five han or yakuman. Enable Renhou before choosing it as the win event.
- Set a **Liable seat** to apply Pao (包) to a confirmed Daisangen or Daisuushii. On tsumo that seat pays the full ron-equivalent value of the liable yakuman. On ron it splits that portion with the discarder or pays it in full if they are the same seat. The liable seat pays the honba. Other yakuman portions follow ordinary payments. This uses the declared melds and the liable seat supplied from the round history. [Responsibility payments](https://riichi.wiki/index.php?title=Sekinin_barai#Point_exchanges)

Each calculation covers one claim using the entered win context. Use the round history to verify furiten and call timing before scoring.

## CLI examples

```powershell
python -m pip install -e .
python -m riichi analyze "123m34555p456678s" --win 8s --method tsumo
python -m riichi analyze "123m34555p45667s"
python -m riichi analyze "12334555p456678s" --game sanma --win 8s --method tsumo --nuki 2 --dora 3z
python -m riichi analyze "123m55p" --win 3m --meld pon:555z --meld pon:666z --meld pon:777z --discarder E --pao-seat W --honba 1
```

The first example scores 2 han and 20 fu for a total of 1,500 points. The second is tenpai on `5s` and `8s`. CLI output is JSON. Run `python -m riichi analyze --help` for all toggles and context fields.

## Vision dataset and commands

Install `.[vision]` for command-line vision, or `.[gui,vision]` for the full desktop app. The detector works with a YOLO11 checkpoint using the project's 37 ordered classes. The ID order is `1m`–`9m`, `1p`–`9p`, `1s`–`9s`, `1z`–`7z`, `0m`, `0p`, `0s`. Print every ID with `python -m riichi classes`. [YOLO11 documentation](https://docs.ultralytics.com/models/yolo11/)

Use separate train, validation, and held-out test photos. Arrange the images and annotations as follows, with matching relative paths and filename stems in each split. Supply an empty `.txt` for a background photo. Each annotated tile uses `class_id x_center y_center width height` in normalized coordinates. The `test` split is optional for training and required for the default evaluation command. [YOLO detection annotation format](https://docs.ultralytics.com/datasets/detect/)

```text
data/
  images/
    train/
    val/
    test/
  labels/
    train/
    val/
    test/
```

`prepare-data` checks image and label pairing, class IDs, bounds, and split coverage. It reports missing classes and writes `riichi.generated.yaml`. Training runs through the explicit `train` command. Evaluation reports precision, recall, mAP50, and mAP50–95 from the selected split. Recognition reports boxes, confidence, and tile codes from a single photo.

```powershell
python -m riichi prepare-data data
python -m riichi train data --output runs --epochs 50 --device cpu
python -m riichi evaluate data --weights runs/tiles/weights/best.pt
python -m riichi recognize hand.jpg --weights runs/tiles/weights/best.pt
python -m riichi analyze-image hand.jpg --weights runs/tiles/weights/best.pt --win-index 14 --method ron
```

Use `--initial-weights path/to/weights.pt` on the train command to start from a local checkpoint. The default starts from the YOLO11n architecture. `--win-index` counts detections from left to right, starting at 1. Use the GUI to correct detections before scoring a photo with missed or mislabeled tiles.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The suite covers notation, hand shape and readiness, yaku and point examples, Sanma, dora, Pao, local rules, dataset validation, the detector contract, and the photo correction workflow. Install `.[gui]` to include the offscreen desktop tests. Vision tests use a simulated detector and run without a training dataset or model weights.

