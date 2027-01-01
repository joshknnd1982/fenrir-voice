# SPDX-License-Identifier: MIT
"""Plain words for the names that synthesizers and languages have inside Speech Dispatcher."""
import re

SYNTHESIZERS = {
    "openevv": "OpenEVV (Eloquence)",
    "rhvoice": "RHVoice",
    "espeak-ng": "eSpeak NG",
    "espeak": "eSpeak",
    "flite": "Flite",
    "pico": "Pico",
    "festival": "Festival",
    "klattara": "Klattara",
    "reloq": "ReLoq C",
    "infovox330": "Infovox 330",
    "dectalk-generic": "DECtalk",
    "sam-generic": "SAM",
    "stspeech-generic": "Atari ST Speech",
    "bestspeech-generic": "BeSTspeech",
    "truevoice-generic": "Centigram TruVoice",
    "microsoft-sapi5-generic": "Microsoft Sam, Mike and Mary",
    "sapi4-generic": "Microsoft SAPI 4 voices",
    "microsoft-speech-platform-generic": "Microsoft David, Zira and Mark",
    "tigerspeech-generic": "Apple Tiger voices",
    "leopardspeech-generic": "Apple Leopard voices",
    "lionspeech-generic": "Apple Lion voices",
}

LANGUAGES = dict(line.split(" ", 1) for line in """
    aa Afar
    ab Abkhazian
    af Afrikaans
    am Amharic
    an Aragonese
    ar Arabic
    as Assamese
    ast Asturian
    az Azerbaijani
    ba Bashkir
    be Belarusian
    bg Bulgarian
    bn Bengali
    bo Tibetan
    bpy Bishnupriya
    br Breton
    bs Bosnian
    ca Catalan
    ceb Cebuano
    chr Cherokee
    ckb Kurdish, Sorani
    cmn Chinese, Mandarin
    co Corsican
    crh Crimean Tatar
    cs Czech
    cv Chuvash
    cy Welsh
    da Danish
    de German
    dv Dhivehi
    dz Dzongkha
    el Greek
    en English
    eo Esperanto
    es Spanish
    et Estonian
    eu Basque
    fa Persian
    fi Finnish
    fil Filipino
    fj Fijian
    fo Faroese
    fr French
    fy Frisian
    ga Irish
    gd Scottish Gaelic
    gl Galician
    gn Guarani
    grc Ancient Greek
    gu Gujarati
    ha Hausa
    hak Hakka Chinese
    haw Hawaiian
    he Hebrew
    hi Hindi
    hr Croatian
    ht Haitian Creole
    hu Hungarian
    hy Armenian
    hyw Western Armenian
    ia Interlingua
    id Indonesian
    ig Igbo
    io Ido
    is Icelandic
    it Italian
    iw Hebrew
    ja Japanese
    jbo Lojban
    jv Javanese
    ka Georgian
    kk Kazakh
    kl Greenlandic
    km Khmer
    kn Kannada
    ko Korean
    kok Konkani
    ku Kurdish
    kw Cornish
    ky Kyrgyz
    la Latin
    lb Luxembourgish
    lfn Lingua Franca Nova
    ln Lingala
    lo Lao
    lt Lithuanian
    ltg Latgalian
    lv Latvian
    mg Malagasy
    mi Maori
    mk Macedonian
    ml Malayalam
    mn Mongolian
    mr Marathi
    ms Malay
    mt Maltese
    mto Totontepec Mixe
    my Burmese
    nb Norwegian Bokmal
    nci Classical Nahuatl
    ne Nepali
    nl Dutch
    nn Norwegian Nynorsk
    no Norwegian
    nog Nogai
    ny Chichewa
    oc Occitan
    om Oromo
    or Odia
    pa Punjabi
    pap Papiamento
    piqd Klingon
    pl Polish
    ps Pashto
    pt Portuguese
    py Pyash
    qdb Lang Belta
    qu Quechua
    quc K'iche'
    qya Quenya
    rm Romansh
    ro Romanian
    ru Russian
    rup Aromanian
    rw Kinyarwanda
    sa Sanskrit
    sc Sardinian
    sd Sindhi
    se Northern Sami
    shn Shan
    si Sinhala
    sjn Sindarin
    sk Slovak
    sl Slovenian
    sm Samoan
    smj Lule Sami
    sn Shona
    so Somali
    sq Albanian
    sr Serbian
    st Sotho
    su Sundanese
    sv Swedish
    sw Swahili
    ta Tamil
    te Telugu
    tg Tajik
    th Thai
    ti Tigrinya
    tk Turkmen
    tl Tagalog
    tn Tswana
    to Tongan
    tr Turkish
    tt Tatar
    ug Uyghur
    uk Ukrainian
    ur Urdu
    uz Uzbek
    vi Vietnamese
    vo Volapuk
    wa Walloon
    wo Wolof
    xh Xhosa
    yi Yiddish
    yo Yoruba
    yue Chinese, Cantonese
    zh Chinese
    zu Zulu
""".replace("    ", "").strip().splitlines())


def synthesizer_name(module: str) -> str:
    """The name that people know, or the inner one where this program doesn't know a better one."""
    if card := re.fullmatch(r"dtpc1-(\d)(\d)(.*)", module):
        return f"DECtalk PC {card[1]}.{card[2]}{card[3].replace('-', ' ').upper()}"
    return SYNTHESIZERS.get(module, module)


def language_name(language: str) -> str:
    code = language.replace("_", "-").partition("-")[0].partition(".")[0].lower()
    return LANGUAGES.get(code, "No language" if code in ("none", "") else language)
