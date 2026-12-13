# Mood photos

The second wallpaper source: one photo per mood of the palette, 3840 × 2160 JPEG, 51 MB
together. They are **not** in this repository or in the image; see
[the ruling in the design](superpowers/specs/2026-12-13-mood-service-design.md#ruling-the-photos-are-not-in-git).
`src/mood/data/photos.json` names each file with its SHA-256; the service serves only
files with exactly that hash.

Install them into the data volume from the archive `mood-photos-1.tar` (made by
`scripts/pack_photos.py`) or from a folder:

```sh
mood photos install /path/to/mood-photos-1.tar
mood photos status
```

Then choose the source per mood: `PUT /v1/wallpapers` with
`{"default": "generated", "overrides": {"night": "photo"}}` ([API](api.md#wallpapers)).

## Credits

Each file is a derivative of a free photo on Unsplash: the free Unsplash photo, cropped by Unsplash's image service to 3840 x 2160 (fit=crop, crop=entropy; night: crop=top), JPEG quality 85.
They are used under the [Unsplash License](https://unsplash.com/license), which does not ask
for attribution; the photographers are named here as a courtesy.

| Mood | Photo | Photographer | SHA-256 |
| --- | --- | --- | --- |
| `calm` | [aq7rqbV3CxQ](https://unsplash.com/photos/aq7rqbV3CxQ) | Chris Barbalis | `6d645bf64c0150968860a57d464c690a3202094bee9a07e5927571e3c2e1130a` |
| `forest` | [gIgciC_WKnY](https://unsplash.com/photos/gIgciC_WKnY) | Alex Gorham | `270ac5129d6be10d7f12177744a7c3c29f16855adf525ab008b99319d5d01581` |
| `ocean` | [GBkssTODNT0](https://unsplash.com/photos/GBkssTODNT0) | Daniel Lerman | `e969e216a2bc168f8016c0a25024a365d59b4b6933b998676d0bdc61567909d6` |
| `sunset` | [htrKpKrt5-Y](https://unsplash.com/photos/htrKpKrt5-Y) | Michael Pointner | `20ba75f8a97585e897b600abbd8f41641aa01e5d600e32dd0db08ec350600849` |
| `focus` | [5p-5FH0NoNs](https://unsplash.com/photos/5p-5FH0NoNs) | Jose Pinto | `06eaf5b2c1dc8805c69d0ee75b384f6eec1d3049b4505f1aaf9eaf60edcbfa96` |
| `lively` | [cDO6al4NEEI](https://unsplash.com/photos/cDO6al4NEEI) | simon | `13a5161c750c02a96ac7f7e3f6a43af97e5e00a05f36a10af174788fe35b862a` |
| `warm` | [BcVfVF0WPqU](https://unsplash.com/photos/BcVfVF0WPqU) | Francesco Ungaro | `e5076f7230096c6397eb8cb90ecac76de9abefcdd2d559437f812e9e4e2481ef` |
| `cold` | [Ac0mdo1cans](https://unsplash.com/photos/Ac0mdo1cans) | Amanda Swanepoel | `af880d8a0ea43f0825be15afdb42a3b6c1b1abe18c50724d060943ea771c5247` |
| `summer` | [WwMEpea0hhc](https://unsplash.com/photos/WwMEpea0hhc) | Katya Lashkay | `7812b67c9d2a5242943dfa5cc463796fece00aab4a73f8f6f17ac7ee0d85c57d` |
| `autumn` | [YedTzmwGzdw](https://unsplash.com/photos/YedTzmwGzdw) | Vitaliy Shevchenko | `53a7548fc87daab322fcd1da19e81ce423b30ef93deed29732dd2b49062208ba` |
| `spring` | [L_FvZkIi_Fw](https://unsplash.com/photos/L_FvZkIi_Fw) | Mikhail Repin | `1125f1bf64b4a98097030d276d36acecb3fb6a8fe3670596b0c11621f2f1677d` |
| `winter` | [1mkVnXqAErM](https://unsplash.com/photos/1mkVnXqAErM) | Alessio Soggetti | `1d840ca381ee32cb2077509c7634c40be7a551f5319b933f97e0f739bd29027b` |
| `mystic` | [oMcTmNHclZI](https://unsplash.com/photos/oMcTmNHclZI) | Condor Wei | `ac77e90167b8ceccafed4209270f8f68f0ce21cb5e27c859077b0d83850b1cdc` |
| `date_night` | [MaD9gumQxGM](https://unsplash.com/photos/MaD9gumQxGM) | Leo Chen | `85359449c88c645a01e7418de3b87f31bf229e2c276ef552f25a2823b9f57203` |
| `nostalgic` | [8rNt6iXWyJU](https://unsplash.com/photos/8rNt6iXWyJU) | simon | `bfcd84d2a505b20f93bfb7a1621d03bd65ede28bf41840529841c1f5cd7466ae` |
| `happy` | [yhtKBu7Llds](https://unsplash.com/photos/yhtKBu7Llds) | Tim Mossholder | `220ad26071a7e1b1b6c409dadd4f0b7706e58ff46d9220751abd3527acf7b925` |
| `melancholic` | [tT_SrSMhhgE](https://unsplash.com/photos/tT_SrSMhhgE) | Glenn Carstens-Peters | `51a708f311a975a35fc1c94b6230c76623920b0ea360a3670d40ed3b6e402f92` |
| `cosmic` | [eNoeWZkO7Zc](https://unsplash.com/photos/eNoeWZkO7Zc) | Alexander Andrews | `d58f397a808f2d9fc9518b5531d894eb264e523ed450ee464257a17d5a9e9a96` |
| `zen` | [A7asc8TrnY4](https://unsplash.com/photos/A7asc8TrnY4) | Hu Chen | `a7201ab198a9ce68b7fae44e71ca8a10e306412fccbfe4fd8234c51423a8cc8c` |
| `cyber` | [Z0aBm6359Oo](https://unsplash.com/photos/Z0aBm6359Oo) | Hiep Duong | `c7ed939f798658804a07a1210c2c0f1adc5dbb88fb29d3107877802372dc415b` |
| `dawn` | [VWxiaKn-lVc](https://unsplash.com/photos/VWxiaKn-lVc) | Tadej Skofic | `2ddfe6883126261819cb5883c223224831cc1a2da44f9fff384274669437ecf0` |
| `morning` | [fnQ_Zk9TQQg](https://unsplash.com/photos/fnQ_Zk9TQQg) | Giana Bleu | `d6abd816b1ee306462ae6e25ba87aa4ca2adb0712cf637cb35787f9484fedf80` |
| `daytime` | [rj6P1M_fz6M](https://unsplash.com/photos/rj6P1M_fz6M) | Florian Schönbrunner | `18fa72dfc0cc09ec535dcbb30488f9a9621bbb2bf8349a4098cfefb1480ab500` |
| `evening` | [2dClJIAR404](https://unsplash.com/photos/2dClJIAR404) | Lucas Gallone | `dea22688a6ed5d1b42f43351947824654a6a560170c96d8414a10bef1aea2678` |
| `night` | [U-Kty6HxcQc](https://unsplash.com/photos/U-Kty6HxcQc) | Benjamin Voros | `04c7e859c553d44f85791ee06d0d318ebe37fba31b21074f161b707586a3ac2c` |
| `sunny` | [NDIegxhmeWw](https://unsplash.com/photos/NDIegxhmeWw) | Craig Melville | `e576482ac0621870f50f7e379a940fae4754f848c533832aabe72ca979c6878f` |
| `cloudy` | [VNsGywdphUY](https://unsplash.com/photos/VNsGywdphUY) | Matthew Smith | `a8c75b19252631209ac1fca8fae0f471eddb0980d13dd9a438595c72d2390a3d` |
| `rainy` | [LAxWiJaxAQE](https://unsplash.com/photos/LAxWiJaxAQE) | Jay Shah | `5cb49d91177f1fc289c5eb71d783004f39b41a404023875167c15607eb5670f2` |
| `foggy` | [JNdFJoWbD6o](https://unsplash.com/photos/JNdFJoWbD6o) | Maria Hada | `90fbd57401fddf0224af8c712d4be9edb6a52623edb01ed7617f6c43d54ca570` |
| `stormy` | [IRHNxX5y_hg](https://unsplash.com/photos/IRHNxX5y_hg) | Dave Hoefler | `59d8f93f3b0597257e1fc066b2a8598506dc42cf68418bfd03d7e034c3370952` |
| `snowy` | [vD6GTr5b7NM](https://unsplash.com/photos/vD6GTr5b7NM) | Evelina Mokrousova | `6f23a645ae407df3e48708a30654d2cb2ced83e816875d48800bceec2fec810e` |
| `party` | [jXkeRL4k6-g](https://unsplash.com/photos/jXkeRL4k6-g) | Dustin Tramel | `c84cab6807cdd196f30a7c303fea87d095c7a76f22b6eab29556d29c0b74ffa2` |
| `anime_nerd` | [_noSmX8Kgoo](https://unsplash.com/photos/_noSmX8Kgoo) | Jezael Melgoza | `d84c1b5556504c2160138b1911e40b0c4983b41b286b582cfb4182fefd64e508` |
| `it_nerd` | [jXd2FSvcRr8](https://unsplash.com/photos/jXd2FSvcRr8) | Umberto | `53fcf262cf962d0d997515533b16982694f2886c2be43d945533f202227ee171` |
| `art_nerd` | [A6Dofq5rVac](https://unsplash.com/photos/A6Dofq5rVac) | Aditya Candra | `4c74dd899b3e48d95641fba5d855307e9f50cc6c4ae9bc88829fd20f99bc7545` |
| `science_nerd` | [RlOAwXt2fEA](https://unsplash.com/photos/RlOAwXt2fEA) | Julia Koblitz | `006ea37966d8186979ec51882a7530ac78d46710c6198ff075d39d706be7ab44` |
| `flower_nerd` | [UxArzYUBXpI](https://unsplash.com/photos/UxArzYUBXpI) | Dejan Zakic | `e4de1e37c4e6f3299701fbb9267177d38a6d32feaa66d9f0adfbed56c41f0552` |
| `history_nerd` | [_YzGQvASeMk](https://unsplash.com/photos/_YzGQvASeMk) | Prateek Katyal | `d913857672b670ad5d28de643b8c95e2f09ef22fd94446c9a5d54dd608ea7fe6` |
| `fantasy_nerd` | [al2GePTI3dM](https://unsplash.com/photos/al2GePTI3dM) | Tony Findeisen | `cdbf879d6432ff83a6614e848e748673d0a8479b54ec132bc2cf2e6fe787cf82` |
| `dnd_nerd` | [n5FnPJjYOhs](https://unsplash.com/photos/n5FnPJjYOhs) | Timothy Dykes | `d3a098280cc41b420367a83d579c948b934eb5f4ac65287c4f3e60396ef78621` |
