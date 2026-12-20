"""English, romaji, and Japanese names used by the scoring displays."""

YAKU_TERMS = {
    "Riichi": ("Riichi", "立直", "Ready declaration"),
    "Double Riichi": ("Daburu riichi", "ダブル立直", "Double ready declaration"),
    "Menzen Tsumo": ("Menzen tsumo", "門前清自摸和", "Closed self-draw"),
    "Ippatsu": ("Ippatsu", "一発", "One-shot win"),
    "Pinfu": ("Pinfu", "平和", "No-fu hand"),
    "Tanyao": ("Tanyao", "断么九", "All simples"),
    "Iipeiko": ("Iipeikou", "一盃口", "Identical sequences"),
    "Ryanpeikou": ("Ryanpeikou", "二盃口", "Two pairs of identical sequences"),
    "Haitei Raoyue": ("Haitei raoyue", "海底撈月", "Last live-wall draw"),
    "Houtei Raoyui": ("Houtei raoyui", "河底撈魚", "Last discard"),
    "Rinshan Kaihou": ("Rinshan kaihou", "嶺上開花", "Kan replacement-tile win"),
    "Chankan": ("Chankan", "搶槓", "Robbing a kan"),
    "Chiitoitsu": ("Chiitoitsu", "七対子", "Seven pairs"),
    "Toitoi": ("Toitoi", "対々和", "All triplets"),
    "San Ankou": ("Sanankou", "三暗刻", "Three concealed triplets"),
    "San Kantsu": ("Sankantsu", "三槓子", "Three quads"),
    "Sanshoku Doukou": ("Sanshoku doukou", "三色同刻", "Same triplet in three suits"),
    "Sanshoku Doujun": ("Sanshoku doujun", "三色同順", "Same sequence in three suits"),
    "Ittsu": ("Ittsu", "一気通貫", "Pure straight"),
    "Chantai": ("Chanta", "混全帯么九", "Outside hand"),
    "Junchan": ("Junchan", "純全帯么九", "Pure outside hand"),
    "Honroutou": ("Honroutou", "混老頭", "All terminals and honors"),
    "Shou Sangen": ("Shousangen", "小三元", "Little three dragons"),
    "Honitsu": ("Honitsu", "混一色", "Half flush"),
    "Chinitsu": ("Chinitsu", "清一色", "Full flush"),
    "Yakuhai (haku)": ("Yakuhai: haku", "役牌・白", "White dragon triplet"),
    "Yakuhai (hatsu)": ("Yakuhai: hatsu", "役牌・發", "Green dragon triplet"),
    "Yakuhai (chun)": ("Yakuhai: chun", "役牌・中", "Red dragon triplet"),
    "Tenhou": ("Tenhou", "天和", "Blessing of heaven"),
    "Chiihou": ("Chiihou", "地和", "Blessing of earth"),
    "Renhou": ("Renhou", "人和", "Blessing of man"),
    "Renhou (yakuman)": ("Renhou", "人和", "Blessing of man"),
    "Kokushi Musou": ("Kokushi musou", "国士無双", "Thirteen orphans"),
    "Kokushi Musou Juusanmen Matchi": ("Kokushi musou juusanmen machi", "国士無双十三面待ち", "Thirteen-sided orphans"),
    "Suu Ankou": ("Suuankou", "四暗刻", "Four concealed triplets"),
    "Suu Ankou Tanki": ("Suuankou tanki", "四暗刻単騎", "Four concealed triplets, pair wait"),
    "Suu Kantsu": ("Suukantsu", "四槓子", "Four quads"),
    "Daisangen": ("Daisangen", "大三元", "Big three dragons"),
    "Dai Suushii": ("Daisuushii", "大四喜", "Big four winds"),
    "Shousuushii": ("Shousuushii", "小四喜", "Little four winds"),
    "Tsuu Iisou": ("Tsuuiisou", "字一色", "All honors"),
    "Ryuuiisou": ("Ryuuiisou", "緑一色", "All green"),
    "Chinroutou": ("Chinroutou", "清老頭", "All terminals"),
    "Chuuren Poutou": ("Chuuren poutou", "九蓮宝燈", "Nine gates"),
    "Daburu Chuuren Poutou": ("Junsei chuuren poutou", "純正九蓮宝燈", "Nine-sided nine gates"),
    "Daisharin": ("Daisharin", "大車輪", "Big wheel"),
    "Daichikurin": ("Daichikurin", "大竹林", "Great bamboo forest"),
    "Daisuurin": ("Daisuurin", "大数隣", "Great neighbors"),
    "Daichisei": ("Daichisei", "大七星", "Seven stars"),
    "Dora": ("Dora", "ドラ", "Dora bonus"),
    "Aka Dora": ("Aka dora", "赤ドラ", "Red five bonus"),
    "Ura Dora": ("Ura dora", "裏ドラ", "Hidden dora bonus"),
    "Nuki Dora": ("Nuki dora", "抜きドラ", "Extracted North bonus"),
}

WINDS = {
    "E": ("East", "Ton", "東"),
    "S": ("South", "Nan", "南"),
    "W": ("West", "Shaa", "西"),
    "N": ("North", "Pei", "北"),
}

for english, romaji, japanese in WINDS.values():
    YAKU_TERMS[f"Yakuhai (seat wind {english.lower()})"] = (
        f"Jikaze: {romaji}", f"自風・{japanese}", f"Seat wind: {english}",
    )
    YAKU_TERMS[f"Yakuhai (round wind {english.lower()})"] = (
        f"Bakaze: {romaji}", f"場風・{japanese}", f"Round wind: {english}",
    )

STATUS_LABELS = {
    "agari": "Winning hand · Agari (和了)",
    "choose_winning_tile": "Complete shape · Select the winning tile",
    "no_yaku": "Complete shape · No scoring pattern (yaku) for this claim",
    "tenpai": "Ready hand · Tenpai (聴牌)",
    "noten": "Hand in progress · Nōten (ノーテン)",
}
