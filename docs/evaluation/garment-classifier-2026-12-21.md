# Garment classifier: making it stop saving wrong answers, 2026-12-21 (BL-100)

The owner's instruction: the classifier must give good answers and wrong answers must not be accepted. This note records what was changed, how it was checked, what it costs, and what is still weak. It follows [the first evaluation](garment-classifier-2026-12-20.md), which found that all 8 wrong answers carried a confidence of 0.6 or more and so would have been saved without asking.

## What was changed

1. **More label names** in `worker/adapters/fashion_clip/labels.py`. The model is zero-shot: it is asked how close a photo is to each label sentence. A garment with no matching label is forced onto the nearest wrong one and, being a close match to that, said with 100% (old underclothes became trousers or a skirt, a corset "a belt" or "a blouse", a bathing costume "a dress", a long fur coat "a dress"). Underwear, swimwear, long coats and more footwear and accessories now have their everyday names (corset, petticoat, bloomers, swimsuit, parka, cowboy boots, wristwatch…). The number of labels went from 49 to 132.
2. **Flattened confidence** (`CATEGORY_TEMPERATURE = 3.0`). The raw probabilities were far too sure of themselves. The label scores are now divided by 3 before the softmax, so only a clear lead reaches the platform's trust level of 0.6 and a close call is sent to the user to confirm. Nothing changes on the platform: it still keeps a category without asking from 0.6.

Temperature 3.0 was chosen from the safe end of a table, not from the best accuracy: at 1.5 to 2.0 the log-loss is best but 1 to 4 wrong answers per set are still saved, and at 3.0 none were on any of the three sets. The price is below.

## Result

Three sets of free-licence photographs (CC0 or public domain), every one labelled by looking at it, never by its search term. The code was frozen before Set C was collected, and Set C was run through the finished code once.

| Set | Photos | Right, before | Wrong and saved without asking, before | Right, after | Kept without asking, after | Of those, wrong, after |
|---|---|---|---|---|---|---|
| Set A, tuned on | 49 | 41 (84%) | 8 | 43 (88%) | 23 | 0 |
| Set B, held out | 57 | 38 (67%) | 11 | 46 (81%) | 30 | 0 |
| Set C, blind | 53 | 37 (70%) | 6 | 47 (89%) | 29 | 0 |

- **On the three sets (159 photos) no wrong answer is saved without asking: 0 of 82.** Before, 25 wrong answers were.
- **The price: about half of the garments (82 of 159) are kept without asking; the rest go to the user to confirm the category.** The platform already has that confirmation step. A smaller `CATEGORY_TEMPERATURE` asks less and is wrong more often.
- Accuracy of the first guess rose from 116 of 159 (73%) to 136 of 159 (86%). The remaining wrong guesses all have a confidence below 0.6 on these sets, so they are asked, not saved.

## What this does not show

- **Set A was used to tune the labels, so its numbers are optimistic. Set B is only half-clean:** its photos were not used to tune, but I looked at the old code's mistakes on it before adding the new labels (the same kinds of mistake as on Set A), so some label additions were informed by it. **Only Set C is a clean test**, and 47 of 53 (89%) with 0 wrong answers saved is the number to rely on.
- **The photos are mostly museum pieces**, many from before 1925 (Set C is entirely 1800 to 1925, children's and women's clothes on mannequins), because that is what is free to use. Modern phone photos of a wardrobe are not in here. Free-licence supply was also thin for bottoms (3 to 5 per set), modern activewear and accessories other than watches and beaded handbags. **How it does on what users really upload is not measured.**
- **Activewear is still weak: 0 of 4 in Set C** (historic bathing costumes look like dresses), 3 of 7 in Set B. They are asked, not saved, but a user with real gym clothes may still be asked often.
- A confidence of 0.6 or more being right 82 times out of 82 is a result on 159 photos, not a guarantee. With more photos some wrong answer will reach 0.6; the figure to watch is "wrong and saved without asking" on real uploads.
- Labels were added from general fashion vocabulary plus what the first evaluation showed. If a new label is added later, run `scripts/evaluate_garment_classifier.py --cutout` on a set that was not used to choose it.

## Every photo

### Set A, tuned on (49 photos)

| Category | Photos | Right |
|---|---|---|
| TOP | 7 | 6 |
| BOTTOM | 5 | 5 |
| DRESS | 6 | 6 |
| OUTERWEAR | 7 | 7 |
| FOOTWEAR | 5 | 5 |
| ACCESSORY | 8 | 8 |
| INNERWEAR | 8 | 3 |
| ACTIVEWEAR | 3 | 3 |

| Photo | Is | Source | Said | Confidence | Kept without asking |
|---|---|---|---|---|---|
| TOP_01.jpg | TOP | Public domain: 204987 ERM B114 46 204987.jpg | TOP | 0.62 | yes |
| TOP_02.jpg | TOP | CC0: Protest t-shirt against DRM on HTML.jpg | ACCESSORY ✗ | 0.26 | no, the user confirms |
| TOP_03.jpg | TOP | CC0: Seto linen shirt (Saatse Museum).jpg | TOP | 0.43 | no, the user confirms |
| TOP_04.jpg | TOP | CC0: Shirt - MET 1979.346.61.jpg | TOP | 0.56 | no, the user confirms |
| TOP_05.jpg | TOP | CC0: Shirt - MET 1979.346.62.jpg | TOP | 0.34 | no, the user confirms |
| TOP_06.jpg | TOP | CC0: Shirt images.jpg | TOP | 0.44 | no, the user confirms |
| TOP_07.jpg | TOP | CC0: Womens Orvis Shirt.jpg | TOP | 0.60 | yes |
| BOTTOM_08.jpg | BOTTOM | CC0: Jeans MET 1978.175.3 B.jpg | BOTTOM | 0.67 | yes |
| BOTTOM_09.jpg | BOTTOM | Public domain: 208110 ERM B146 82 208110.jpg | BOTTOM | 0.52 | no, the user confirms |
| BOTTOM_10.jpg | BOTTOM | Public domain: 216788 ERM B114 20 216788.jpg | BOTTOM | 0.65 | yes |
| BOTTOM_11.jpg | BOTTOM | CC0: Men's trousers inside out.jpg | BOTTOM | 0.44 | no, the user confirms |
| BOTTOM_12.jpg | BOTTOM | CC0: Traditional Mari trousers Q7098.jpg | BOTTOM | 0.47 | no, the user confirms |
| DRESS_13.jpg | DRESS | CC0: Dress MET 11.60.228 F.jpg | DRESS | 0.49 | no, the user confirms |
| DRESS_14.jpg | DRESS | CC0: Dress MET 1982.82.4 F2.jpg | DRESS | 0.60 | no, the user confirms |
| DRESS_15.jpg | DRESS | CC0: Dress MET 1990.27.2a-b front CP4.jpg | DRESS | 0.62 | yes |
| DRESS_16.jpg | DRESS | CC0: Dress MET 46.88.1 F.jpg | DRESS | 0.70 | yes |
| DRESS_17.jpg | DRESS | CC0: Dress MET DP153976.jpg | DRESS | 0.51 | no, the user confirms |
| DRESS_18.jpg | DRESS | CC0: Dress MET DT11828.jpg | DRESS | 0.73 | yes |
| OUTERWEAR_19.jpg | OUTERWEAR | CC0: Norma Kamali "Sleeping Bag" coat, 1980-1985.jpg | OUTERWEAR | 0.70 | yes |
| OUTERWEAR_20.jpg | OUTERWEAR | CC0: Coat - MET 1995.452 F.jpg | OUTERWEAR | 0.54 | no, the user confirms |
| OUTERWEAR_21.jpg | OUTERWEAR | CC0: Coat - MET 2009.300.333a, b.jpg | OUTERWEAR | 0.75 | yes |
| OUTERWEAR_22.jpg | OUTERWEAR | CC0: Coat MET 1977.298 F.jpg | OUTERWEAR | 0.62 | yes |
| OUTERWEAR_23.jpg | OUTERWEAR | CC0: Coat MET 1986.73.3 F.jpg | OUTERWEAR | 0.85 | yes |
| OUTERWEAR_24.jpg | OUTERWEAR | CC0: Coat MET 1988.300 B.jpg | OUTERWEAR | 0.52 | no, the user confirms |
| OUTERWEAR_25.jpg | OUTERWEAR | CC0: Coat MET DT1708.jpg | OUTERWEAR | 0.61 | yes |
| FOOTWEAR_26.jpg | FOOTWEAR | CC0: Balenciaga shoes with huge soles, sold at Roppongi Hills shop.jpg | FOOTWEAR | 0.78 | yes |
| FOOTWEAR_27.jpg | FOOTWEAR | CC0: Balenciaga shoes with huge soles, sold at Roppongi Hills shop 2.jpg | FOOTWEAR | 0.61 | yes |
| FOOTWEAR_28.jpg | FOOTWEAR | CC0: Evening shoes MET CI42.78ab B.jpg | FOOTWEAR | 0.76 | yes |
| FOOTWEAR_29.jpg | FOOTWEAR | CC0: Shoes - MET 1978.183a, b.jpg | FOOTWEAR | 0.81 | yes |
| FOOTWEAR_30.jpg | FOOTWEAR | CC0: Shoes MET 1976.300.3ab B.jpg | FOOTWEAR | 0.66 | yes |
| ACCESSORY_31.jpg | ACCESSORY | CC0: Belt MET 09.21.18.jpg | ACCESSORY | 0.67 | yes |
| ACCESSORY_32.jpg | ACCESSORY | CC0: Belt MET 32.2.26 no scale.jpg | ACCESSORY | 0.32 | no, the user confirms |
| ACCESSORY_33.jpg | ACCESSORY | CC0: Belt MET DP701989.jpg | ACCESSORY | 0.58 | no, the user confirms |
| ACCESSORY_34.jpg | ACCESSORY | CC0: Black stretch woven polyester belt with brown chape.jpg | ACCESSORY | 0.70 | yes |
| ACCESSORY_35.jpg | ACCESSORY | CC0: Czech belt - late 19 c - The Center of Traditional Folk Culture of the Middle Urals.jpg | ACCESSORY | 0.59 | no, the user confirms |
| ACCESSORY_36.jpg | ACCESSORY | CC0: Hat MET 29.158.485 S.jpg | ACCESSORY | 0.59 | no, the user confirms |
| ACCESSORY_37.jpg | ACCESSORY | CC0: Hat MET DP-13610-008.jpg | ACCESSORY | 0.45 | no, the user confirms |
| ACCESSORY_38.jpg | ACCESSORY | CC0: Hat MET DP151840.jpg | ACCESSORY | 0.35 | no, the user confirms |
| INNERWEAR_39.jpg | INNERWEAR | CC0: Suva brand socks.jpg | ACTIVEWEAR ✗ | 0.34 | no, the user confirms |
| INNERWEAR_40.jpg | INNERWEAR | CC0: Suva socks.jpg | INNERWEAR | 0.46 | no, the user confirms |
| INNERWEAR_41.jpg | INNERWEAR | CC0: Wikimedia Hackathon 2024 - Wikipedia socks and candy table.jpg | ACCESSORY ✗ | 0.26 | no, the user confirms |
| INNERWEAR_42.jpg | INNERWEAR | CC0: Underwear MET 69.108.131c CP1.jpg | BOTTOM ✗ | 0.52 | no, the user confirms |
| INNERWEAR_43.jpg | INNERWEAR | CC0: Underwear MET 69.108.131f-g CP1.jpg | INNERWEAR | 0.64 | yes |
| INNERWEAR_44.jpg | INNERWEAR | CC0: Underwear MET CI40.110.14b F.jpg | BOTTOM ✗ | 0.39 | no, the user confirms |
| INNERWEAR_45.jpg | INNERWEAR | CC0: Underwear MET CI44.48.11a F.jpg | INNERWEAR | 0.72 | yes |
| INNERWEAR_46.jpg | INNERWEAR | CC0: Underwear MET CI44.48.11b F.jpg | BOTTOM ✗ | 0.49 | no, the user confirms |
| ACTIVEWEAR_47.jpg | ACTIVEWEAR | CC0: Kneeskin.jpg | ACTIVEWEAR | 0.80 | yes |
| ACTIVEWEAR_48.jpg | ACTIVEWEAR | CC0: Northeastern Illinois basketball jersey.jpg | ACTIVEWEAR | 0.76 | yes |
| ACTIVEWEAR_49.jpg | ACTIVEWEAR | CC0: LegskinSwimsuit.jpg | ACTIVEWEAR | 0.55 | no, the user confirms |

### Set B, held out (57 photos)

| Category | Photos | Right |
|---|---|---|
| TOP | 8 | 3 |
| BOTTOM | 3 | 3 |
| DRESS | 5 | 5 |
| OUTERWEAR | 9 | 8 |
| FOOTWEAR | 11 | 11 |
| ACCESSORY | 6 | 6 |
| INNERWEAR | 8 | 7 |
| ACTIVEWEAR | 7 | 3 |

| Photo | Is | Source | Said | Confidence | Kept without asking |
|---|---|---|---|---|---|
| TOP_01.jpg | TOP | CC0: ANSOL.org t-shirt.jpg | ACCESSORY ✗ | 0.24 | no, the user confirms |
| TOP_02.jpg | TOP | CC0: ANSOL t-shirt.jpg | ACCESSORY ✗ | 0.29 | no, the user confirms |
| TOP_03.jpg | TOP | CC0: Drupalday Aveiro 2023 t-shirt.jpg | OUTERWEAR ✗ | 0.25 | no, the user confirms |
| TOP_04.jpg | TOP | CC0: T-shirt mocup gray.jpg | TOP | 0.45 | no, the user confirms |
| TOP_05.jpg | TOP | CC0: T-shirt mocup white.jpg | TOP | 0.50 | no, the user confirms |
| TOP_06.jpg | TOP | CC0: WikiCon Portugal 2024 official t-shirt.jpg | ACTIVEWEAR ✗ | 0.27 | no, the user confirms |
| TOP_07.jpg | TOP | CC0: Blouse, Shawnee, Oklahoma, probably late 19th century - Native American collection - Peabody Museum, Harvard University - DSC05503.JPG | TOP | 0.47 | no, the user confirms |
| TOP_08.jpg | TOP | CC0: Blouse MET 41.64 B.jpg | DRESS ✗ | 0.44 | no, the user confirms |
| BOTTOM_09.jpg | BOTTOM | CC0: Pantaloons MET 1970.281.6 B.jpg | BOTTOM | 0.49 | no, the user confirms |
| BOTTOM_10.jpg | BOTTOM | CC0: Pantaloons MET 1970.281.6 F.jpg | BOTTOM | 0.54 | no, the user confirms |
| BOTTOM_11.jpg | BOTTOM | CC0: Pantaloons MET 1970.281.7 B.jpg | BOTTOM | 0.50 | no, the user confirms |
| DRESS_12.jpg | DRESS | CC0: Afternoon dress MET C.I.50.39 F.jpg | DRESS | 0.74 | yes |
| DRESS_13.jpg | DRESS | CC0: Dress MET 170246.jpg | DRESS | 0.71 | yes |
| DRESS_14.jpg | DRESS | CC0: Dress MET 2008.191 F.jpg | DRESS | 0.57 | no, the user confirms |
| DRESS_15.jpg | DRESS | CC0: Dress MET CI50.102.8.jpg | DRESS | 0.38 | no, the user confirms |
| DRESS_16.jpg | DRESS | CC0: Dress MET DP143249.jpg | DRESS | 0.54 | no, the user confirms |
| OUTERWEAR_17.jpg | OUTERWEAR | CC0: Alutiiq qanganaq (man's parka), ground squirrel pelts, Anchorage Museum.jpg | TOP ✗ | 0.31 | no, the user confirms |
| OUTERWEAR_18.jpg | OUTERWEAR | CC0: Boy's parka and pants, Nunavimiut, eastern Hudson Bay, 1910-1914- Royal Ontario Museum - DSC00307.JPG | OUTERWEAR | 0.77 | yes |
| OUTERWEAR_19.jpg | OUTERWEAR | CC0: Demibuff Nerz-Parka (1).jpg | OUTERWEAR | 0.84 | yes |
| OUTERWEAR_20.jpg | OUTERWEAR | CC0: Demibuff Nerz-Parka (2).jpg | OUTERWEAR | 0.83 | yes |
| OUTERWEAR_21.jpg | OUTERWEAR | CC0: Man's eider duck feather parka, Qikirtamiut, Belcher Islands, Hudson Bay, c. 1914 - Royal Ontario Museum - DSC00312.JPG | OUTERWEAR | 0.82 | yes |
| OUTERWEAR_22.jpg | OUTERWEAR | CC0: Military overcoat MET 41.632a-b CP2.jpg | OUTERWEAR | 0.58 | no, the user confirms |
| OUTERWEAR_23.jpg | OUTERWEAR | CC0: Overcoat MET 1973.65.1 B.jpg | OUTERWEAR | 0.66 | yes |
| OUTERWEAR_24.jpg | OUTERWEAR | CC0: Overcoat MET 64.37 CP2.jpg | OUTERWEAR | 0.81 | yes |
| OUTERWEAR_25.jpg | OUTERWEAR | CC0: Overcoat MET C.I.60.22.5 B.jpg | OUTERWEAR | 0.45 | no, the user confirms |
| FOOTWEAR_26.jpg | FOOTWEAR | CC0: Adidas Forum.jpg | FOOTWEAR | 0.77 | yes |
| FOOTWEAR_27.jpg | FOOTWEAR | CC0: Adidas SL 72 OG.jpg | FOOTWEAR | 0.66 | yes |
| FOOTWEAR_28.jpg | FOOTWEAR | CC0: Adidas SL 72 RS.jpg | FOOTWEAR | 0.73 | yes |
| FOOTWEAR_29.jpg | FOOTWEAR | CC0: Adidas Samba OG.jpg | FOOTWEAR | 0.68 | yes |
| FOOTWEAR_30.jpg | FOOTWEAR | CC0: Adidas Top Ten.jpg | FOOTWEAR | 0.80 | yes |
| FOOTWEAR_31.jpg | FOOTWEAR | CC0: Avia Shoes.jpg | FOOTWEAR | 0.68 | yes |
| FOOTWEAR_32.jpg | FOOTWEAR | CC0: Boots - 17c - Ryazan Kremlin Museum.jpg | FOOTWEAR | 0.43 | no, the user confirms |
| FOOTWEAR_33.jpg | FOOTWEAR | CC0: Boots - 19-20c - Museum of Moscow.jpg | FOOTWEAR | 0.72 | yes |
| FOOTWEAR_34.jpg | FOOTWEAR | CC0: Chinese boots for bound feet, Shanghai, early 20th century, leather - Bata Shoe Museum - DSC00077.JPG | FOOTWEAR | 0.39 | no, the user confirms |
| FOOTWEAR_35.jpg | FOOTWEAR | CC0: Czech Moravian dance boots, 1938, leather - Bata Shoe Museum - DSC00267.JPG | FOOTWEAR | 0.89 | yes |
| FOOTWEAR_36.jpg | FOOTWEAR | CC0: Mongolian Leather Boots (19795007915).jpg | FOOTWEAR | 0.62 | yes |
| ACCESSORY_37.jpg | ACCESSORY | CC0: Eric Didier 2017 (Unsplash).jpg | ACCESSORY | 0.85 | yes |
| ACCESSORY_38.jpg | ACCESSORY | CC0: Fashion-wristwatch-time-watch (24217032812).jpg | ACCESSORY | 0.90 | yes |
| ACCESSORY_39.jpg | ACCESSORY | CC0: Mondaine Classic A669.30008.16SBO watch.jpg | ACCESSORY | 0.90 | yes |
| ACCESSORY_40.jpg | ACCESSORY | CC0: Pexels-iana-pugachova-407924-1134041.jpg | ACCESSORY | 0.86 | yes |
| ACCESSORY_41.jpg | ACCESSORY | CC0: Qol soat.jpg | ACCESSORY | 0.83 | yes |
| ACCESSORY_42.jpg | ACCESSORY | CC0: Quartz clock.jpg | ACCESSORY | 0.86 | yes |
| INNERWEAR_43.jpg | INNERWEAR | CC0: Brassiere hooks-and-eyes back closure (inside).jpg | INNERWEAR | 0.36 | no, the user confirms |
| INNERWEAR_44.jpg | INNERWEAR | CC0: Brassiere hooks-and-eyes back closure (outside).jpg | INNERWEAR | 0.45 | no, the user confirms |
| INNERWEAR_45.jpg | INNERWEAR | CC0: Hot Pink 32D Push-Up Bra.jpg | INNERWEAR | 0.64 | yes |
| INNERWEAR_46.jpg | INNERWEAR | CC0: Corset - MET C.I.47.44.2a, b.jpg | INNERWEAR | 0.81 | yes |
| INNERWEAR_47.jpg | INNERWEAR | CC0: Corset MET 1984.8 d.jpg | ACCESSORY ✗ | 0.34 | no, the user confirms |
| INNERWEAR_48.jpg | INNERWEAR | CC0: Corset MET 1987.238 F.jpg | INNERWEAR | 0.61 | yes |
| INNERWEAR_49.jpg | INNERWEAR | CC0: Corset MET 2006.545 F.jpg | INNERWEAR | 0.61 | yes |
| INNERWEAR_50.jpg | INNERWEAR | CC0: Corset MET C.I.45.27.jpg | INNERWEAR | 0.75 | yes |
| ACTIVEWEAR_51.jpg | ACTIVEWEAR | CC0: 1983 Carnegie Mellon Football Jersey.jpg | ACTIVEWEAR | 0.77 | yes |
| ACTIVEWEAR_52.jpg | ACTIVEWEAR | CC0: Camiseta LDU QUITO 1994.JPG | ACTIVEWEAR | 0.44 | no, the user confirms |
| ACTIVEWEAR_53.jpg | ACTIVEWEAR | CC0: Carnegie Mellon Football 2023 Red Jersey.jpg | ACTIVEWEAR | 0.76 | yes |
| ACTIVEWEAR_54.jpg | ACTIVEWEAR | CC0: Bathing suit - MET 1977.308.4a–c.jpg | DRESS ✗ | 0.36 | no, the user confirms |
| ACTIVEWEAR_55.jpg | ACTIVEWEAR | CC0: Bathing suit - MET 1979.368a, b.jpg | DRESS ✗ | 0.57 | no, the user confirms |
| ACTIVEWEAR_56.jpg | ACTIVEWEAR | CC0: Bathing suit MET 1975.227.6 B.jpg | DRESS ✗ | 0.33 | no, the user confirms |
| ACTIVEWEAR_57.jpg | ACTIVEWEAR | CC0: Bathing suit MET CI42.102.1ab F.jpg | DRESS ✗ | 0.39 | no, the user confirms |

### Set C, blind (53 photos)

| Category | Photos | Right |
|---|---|---|
| TOP | 6 | 5 |
| BOTTOM | 5 | 5 |
| DRESS | 7 | 7 |
| OUTERWEAR | 7 | 6 |
| FOOTWEAR | 8 | 8 |
| ACCESSORY | 8 | 8 |
| INNERWEAR | 8 | 8 |
| ACTIVEWEAR | 4 | 0 |

| Photo | Is | Source | Said | Confidence | Kept without asking |
|---|---|---|---|---|---|
| TOP_01.jpg | TOP | CC0: Met 49.3.54 (Blouse, 1890–99): Blouse | TOP | 0.47 | no, the user confirms |
| TOP_02.jpg | TOP | CC0: Met 1980.246.8 (Blouse, ca. 1890): Blouse | TOP | 0.54 | no, the user confirms |
| TOP_03.jpg | TOP | CC0: Met 1983.93.2 (Blouse, ca. 1824): Blouse | TOP | 0.55 | no, the user confirms |
| TOP_04.jpg | TOP | CC0: Met C.I.38.23.271 (Blouse, 1861–63): Blouse | TOP | 0.31 | no, the user confirms |
| TOP_05.jpg | TOP | CC0: Met 2009.300.4541 (Blouse, ca. 1860): Blouse | OUTERWEAR ✗ | 0.39 | no, the user confirms |
| TOP_06.jpg | TOP | CC0: Met 2009.300.6538 (Blouse, ca. 1860): Blouse | TOP | 0.38 | no, the user confirms |
| BOTTOM_07.jpg | BOTTOM | CC0: Met C.I.39.87 (Trousers, ca. 1835): Trousers | BOTTOM | 0.51 | no, the user confirms |
| BOTTOM_08.jpg | BOTTOM | CC0: Met C.I.49.49.2 (Trousers, 1890s): Trousers | BOTTOM | 0.55 | no, the user confirms |
| BOTTOM_09.jpg | BOTTOM | CC0: Met 1974.194.8 (Trousers, ca. 1850): Trousers | BOTTOM | 0.58 | no, the user confirms |
| BOTTOM_10.jpg | BOTTOM | CC0: Met 2009.300.6251 (Trousers, 1830–39): Trousers | BOTTOM | 0.76 | yes |
| BOTTOM_11.jpg | BOTTOM | CC0: Met 2009.300.6456 (Trousers, 1856): Trousers | BOTTOM | 0.59 | no, the user confirms |
| DRESS_12.jpg | DRESS | CC0: Met 2009.300.686a, b (Dress, ca. 1855): Dress | DRESS | 0.53 | no, the user confirms |
| DRESS_13.jpg | DRESS | CC0: Met 2009.300.3049a, b (Dress, ca. 1885): Dress | DRESS | 0.49 | no, the user confirms |
| DRESS_14.jpg | DRESS | CC0: Met 2009.300.666 (Dress, ca. 1890): Dress | DRESS | 0.37 | no, the user confirms |
| DRESS_15.jpg | DRESS | CC0: Met 1971.242.1a–e (Dress, ca. 1820): Dress | DRESS | 0.77 | yes |
| DRESS_16.jpg | DRESS | CC0: Met 2009.300.660a, b (Dress, 1840–60): Dress | DRESS | 0.71 | yes |
| DRESS_17.jpg | DRESS | CC0: Met 2009.300.2858a–c (Dress, ca. 1885): Dress | DRESS | 0.62 | yes |
| DRESS_18.jpg | DRESS | CC0: Met 2009.300.645 (Dress, ca. 1835): Dress | DRESS | 0.67 | yes |
| OUTERWEAR_19.jpg | OUTERWEAR | CC0: Met 2009.300.671 (Coat, 1880–89): Coat | OUTERWEAR | 0.77 | yes |
| OUTERWEAR_20.jpg | OUTERWEAR | CC0: Met 2009.300.2801a, b (Coat, 1868): Coat | OUTERWEAR | 0.51 | no, the user confirms |
| OUTERWEAR_21.jpg | OUTERWEAR | CC0: Met 2009.300.2857 (Coat, 1876): Coat | OUTERWEAR | 0.40 | no, the user confirms |
| OUTERWEAR_22.jpg | OUTERWEAR | CC0: Met C.I.42.88 (Coat, 19th century): Coat | OUTERWEAR | 0.50 | no, the user confirms |
| OUTERWEAR_23.jpg | OUTERWEAR | CC0: Met 2009.300.901 (Coat, 1882): Coat | OUTERWEAR | 0.80 | yes |
| OUTERWEAR_24.jpg | OUTERWEAR | CC0: Met 1984.83 (Coat, ca. 1845): Coat | OUTERWEAR | 0.66 | yes |
| OUTERWEAR_25.jpg | OUTERWEAR | CC0: Met 2009.300.2899a, b (Coat, 1895–1900): Coat | DRESS ✗ | 0.51 | no, the user confirms |
| FOOTWEAR_26.jpg | FOOTWEAR | CC0: Met 2009.300.4526a, b (Shoes, 1866): Shoes | FOOTWEAR | 0.75 | yes |
| FOOTWEAR_27.jpg | FOOTWEAR | CC0: Met 2009.300.2990a, b (Shoes, 1875–95): Shoes | FOOTWEAR | 0.83 | yes |
| FOOTWEAR_28.jpg | FOOTWEAR | CC0: Met 2009.300.3188a, b (Shoes, 1880–85): Shoes | FOOTWEAR | 0.85 | yes |
| FOOTWEAR_29.jpg | FOOTWEAR | CC0: Met 2009.300.1591a–d (Shoes, 1840–49): Shoes | FOOTWEAR | 0.79 | yes |
| FOOTWEAR_30.jpg | FOOTWEAR | CC0: Met 2009.300.3340a, b (Shoes, 1840–49): Shoes | FOOTWEAR | 0.75 | yes |
| FOOTWEAR_31.jpg | FOOTWEAR | CC0: Met 2009.300.1464a, b (Shoes, 1845–60): Shoes | FOOTWEAR | 0.82 | yes |
| FOOTWEAR_32.jpg | FOOTWEAR | CC0: Met 2009.300.2991a, b (Shoes, ca. 1880): Shoes | FOOTWEAR | 0.82 | yes |
| FOOTWEAR_33.jpg | FOOTWEAR | CC0: Met 2009.300.3342a, b (Shoes, ca. 1860): Shoes | FOOTWEAR | 0.77 | yes |
| ACCESSORY_34.jpg | ACCESSORY | CC0: Met 2009.300.1918 (Bag, fourth quarter 19th century): Bag | ACCESSORY | 0.59 | no, the user confirms |
| ACCESSORY_35.jpg | ACCESSORY | CC0: Met 48.187.662 (Bag, late 19th century): Bag | ACCESSORY | 0.70 | yes |
| ACCESSORY_36.jpg | ACCESSORY | CC0: Met 2009.300.2251 (Bag, 1838): Bag | ACCESSORY | 0.29 | no, the user confirms |
| ACCESSORY_37.jpg | ACCESSORY | CC0: Met 48.187.655 (Bag, mid-19th century): Bag | ACCESSORY | 0.72 | yes |
| ACCESSORY_38.jpg | ACCESSORY | CC0: Met 48.187.656 (Bag, mid-19th century): Bag | ACCESSORY | 0.60 | no, the user confirms |
| ACCESSORY_39.jpg | ACCESSORY | CC0: Met 48.187.657 (Bag, 1825–35): Bag | ACCESSORY | 0.66 | yes |
| ACCESSORY_40.jpg | ACCESSORY | CC0: Met 48.187.659 (Bag, 1820–30): Bag | ACCESSORY | 0.63 | yes |
| ACCESSORY_41.jpg | ACCESSORY | CC0: Met 48.187.664 (Bag, late 19th century): Bag | ACCESSORY | 0.72 | yes |
| INNERWEAR_42.jpg | INNERWEAR | CC0: Met 2009.300.3190a–c (Corset, ca. 1890): Corset | INNERWEAR | 0.86 | yes |
| INNERWEAR_43.jpg | INNERWEAR | CC0: Met 2009.300.3112a–d (Corset, ca. 1885): Corset | INNERWEAR | 0.84 | yes |
| INNERWEAR_44.jpg | INNERWEAR | CC0: Met 2009.300.3113a–c (Corset, ca. 1890): Corset | INNERWEAR | 0.83 | yes |
| INNERWEAR_45.jpg | INNERWEAR | CC0: Met 2009.300.3110a, b (Corset, ca. 1880): Corset | INNERWEAR | 0.85 | yes |
| INNERWEAR_46.jpg | INNERWEAR | CC0: Met 2009.300.3106a–c (Corset, 1876): Corset | INNERWEAR | 0.71 | yes |
| INNERWEAR_47.jpg | INNERWEAR | CC0: Met 2009.300.6643 (Corset, ca. 1885): Corset | INNERWEAR | 0.86 | yes |
| INNERWEAR_48.jpg | INNERWEAR | CC0: Met 2009.300.6642 (Corset, ca. 1880): Corset | INNERWEAR | 0.86 | yes |
| INNERWEAR_49.jpg | INNERWEAR | CC0: Met 2009.300.6650a, b (Corset, ca. 1890): Corset | INNERWEAR | 0.78 | yes |
| ACTIVEWEAR_50.jpg | ACTIVEWEAR | CC0: Met 1972.247.12a, b (Bathing suit, ca. 1900): Bathing suit | DRESS ✗ | 0.54 | no, the user confirms |
| ACTIVEWEAR_51.jpg | ACTIVEWEAR | CC0: Met 1977.308.4a–c (Bathing suit, 1900–1910): Bathing suit | DRESS ✗ | 0.38 | no, the user confirms |
| ACTIVEWEAR_52.jpg | ACTIVEWEAR | CC0: Met C.I.42.102.1a, b (Bathing suit, 1885): Bathing suit | DRESS ✗ | 0.37 | no, the user confirms |
| ACTIVEWEAR_53.jpg | ACTIVEWEAR | CC0: Met 1975.227.5a, b (Bathing suit, ca. 1900): Bathing suit | DRESS ✗ | 0.53 | no, the user confirms |

