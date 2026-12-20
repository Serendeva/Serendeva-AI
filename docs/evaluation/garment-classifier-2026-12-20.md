# Garment classifier evaluation, 2026-12-20 (BL-100)

> **Superseded on 2026-12-21** by [garment-classifier-2026-12-21.md](garment-classifier-2026-12-21.md): the labels and the confidence were changed after this run, and the numbers below are those of the code *before* the change.

The evaluation table the card asks for: the real FashionCLIP model on real free-licence photographs, at least three in every category, with the answers and the wrong answers written down. Labels in `worker/adapters/fashion_clip/labels.py` were **not** changed after seeing these results (the card says not to tune the labels to the test set).

## How it was run

- 49 photographs, all CC0 or public domain on Wikimedia Commons (the list with titles is at the end), collected by searching for each kind of garment and then **labelled by looking at each picture**, not by the search term. Pictures with people, drawings, paintings and close-up details were left out.
- `scripts/evaluate_garment_classifier.py` with the pinned model (`fashion-clip@7e3ba62`), twice: on the photos as they are, and with `--cutout`, which removes the background with U2-Netp first, as the pipeline does. The second is the one that counts.
- Intel Core i7-13700H, Python 3.12 in `python:3.12-slim`, CPU only. Classification alone took 129 ms per photo (as they are) and 188 ms (cut out), after a 4 s model load.

## What the set is, and is not

Mostly museum photographs (the Metropolitan Museum of Art): historic garments, on mannequins or flat, on plain backgrounds, plus a few modern product and phone photos. That is friendlier than a phone photo of a wardrobe in some ways (clean backgrounds) and harder in others (historic cuts: petticoats, drawers, tailcoats). It is **not** a sample of what users will upload. Modern sportswear and underwear are rare under free licences, and most such photos show people, so **activewear has exactly three photographs and innerwear is mostly socks and historic underclothes**. Hats, bags, watches and sunglasses are under-represented in the accessory group (belts, necklaces and hats). One item sometimes appears in more than one picture; I kept one picture per item where I noticed it.

## Result

**Pipeline (cut out first): 41 of 49 right (84%).** Photos as they are: 42 of 49 (86%).

| Category | Photos | Right, cut out first | Right, as they are |
|---|---|---|---|
| TOP | 7 | 6 | 6 |
| BOTTOM | 5 | 5 | 5 |
| DRESS | 6 | 6 | 6 |
| OUTERWEAR | 7 | 5 | 7 |
| FOOTWEAR | 5 | 5 | 5 |
| ACCESSORY | 8 | 8 | 8 |
| INNERWEAR | 8 | 4 | 3 |
| ACTIVEWEAR | 3 | 2 | 2 |

## Wrong answers (cut out first)

| Photo | Is | Said | Confidence | Trusted by the platform (0.6 or more)? |
|---|---|---|---|---|
| ACTIVEWEAR_47.jpg | ACTIVEWEAR | DRESS | 0.99 | yes, so it would be saved wrongly |
| INNERWEAR_42.jpg | INNERWEAR | BOTTOM | 0.67 | yes, so it would be saved wrongly |
| INNERWEAR_44.jpg | INNERWEAR | BOTTOM | 1.00 | yes, so it would be saved wrongly |
| INNERWEAR_45.jpg | INNERWEAR | TOP | 0.97 | yes, so it would be saved wrongly |
| INNERWEAR_46.jpg | INNERWEAR | BOTTOM | 0.98 | yes, so it would be saved wrongly |
| OUTERWEAR_20.jpg | OUTERWEAR | TOP | 0.70 | yes, so it would be saved wrongly |
| OUTERWEAR_24.jpg | OUTERWEAR | DRESS | 0.65 | yes, so it would be saved wrongly |
| TOP_05.jpg | TOP | DRESS | 0.73 | yes, so it would be saved wrongly |

**8 of the 8 wrong answers have a confidence of 0.6 or more**, so the platform would store the wrong category without asking. Several are at 0.97 to 1.00, so the confidence number does not warn about them. What the mistakes look like: historic underclothes (drawers, petticoats) read as `BOTTOM` or `TOP`, which is defensible for a drawer but is not the category the app would use; a black one-piece athletic suit read as `DRESS`; a long coat read as `DRESS`; a plain chemise read as `DRESS`.

## What this says and what it does not

- On this set the classifier is right about four times in five, near-perfect on tops, bottoms, dresses, footwear and accessories, and weak on innerwear and activewear. Three of those categories have eight photographs or fewer, so one picture moves a percentage a lot: read the counts, not the percentages.
- Cutting the background out first did **not** help here (41 against 42), unlike what the script's older note assumed. With 49 photographs that difference is one picture and is noise.
- Not tried: the other half of the footwear and accessory ranges (sneaker soles, handbags, watches), photos taken by phone in poor light, garments on a bed, and any photo of a person wearing the garment (the product uploads one garment at a time).
- A wrong answer above 0.6 is a product decision, not just a model problem: either a higher trust threshold for the categories that confuse most (innerwear and activewear), or confirming every category, or accepting it. Not decided here.

## Every photo

| Photo | Is | Source (Wikimedia Commons file) | Licence | As they are | Cut out first |
|---|---|---|---|---|---|
| TOP_01.jpg | TOP | 204987 ERM B114 46 204987.jpg | Public domain | TOP 0.98 | TOP 0.99 |
| TOP_02.jpg | TOP | Protest t-shirt against DRM on HTML.jpg | CC0 | TOP 1.00 | TOP 0.43 |
| TOP_03.jpg | TOP | Seto linen shirt (Saatse Museum).jpg | CC0 | TOP 0.79 | TOP 0.91 |
| TOP_04.jpg | TOP | Shirt - MET 1979.346.61.jpg | CC0 | TOP 0.96 | TOP 0.96 |
| TOP_05.jpg | TOP | Shirt - MET 1979.346.62.jpg | CC0 | DRESS 0.67 ✗ | DRESS 0.73 ✗ |
| TOP_06.jpg | TOP | Shirt images.jpg | CC0 | TOP 0.99 | TOP 0.99 |
| TOP_07.jpg | TOP | Womens Orvis Shirt.jpg | CC0 | TOP 0.99 | TOP 1.00 |
| BOTTOM_08.jpg | BOTTOM | Jeans MET 1978.175.3 B.jpg | CC0 | BOTTOM 0.99 | BOTTOM 0.99 |
| BOTTOM_09.jpg | BOTTOM | 208110 ERM B146 82 208110.jpg | Public domain | BOTTOM 0.98 | BOTTOM 0.98 |
| BOTTOM_10.jpg | BOTTOM | 216788 ERM B114 20 216788.jpg | Public domain | BOTTOM 1.00 | BOTTOM 0.99 |
| BOTTOM_11.jpg | BOTTOM | Men's trousers inside out.jpg | CC0 | BOTTOM 0.68 | BOTTOM 0.78 |
| BOTTOM_12.jpg | BOTTOM | Traditional Mari trousers Q7098.jpg | CC0 | BOTTOM 0.98 | BOTTOM 0.99 |
| DRESS_13.jpg | DRESS | Dress MET 11.60.228 F.jpg | CC0 | DRESS 0.97 | DRESS 0.96 |
| DRESS_14.jpg | DRESS | Dress MET 1982.82.4 F2.jpg | CC0 | DRESS 0.99 | DRESS 0.99 |
| DRESS_15.jpg | DRESS | Dress MET 1990.27.2a-b front CP4.jpg | CC0 | DRESS 1.00 | DRESS 0.98 |
| DRESS_16.jpg | DRESS | Dress MET 46.88.1 F.jpg | CC0 | DRESS 0.99 | DRESS 1.00 |
| DRESS_17.jpg | DRESS | Dress MET DP153976.jpg | CC0 | DRESS 0.98 | DRESS 0.96 |
| DRESS_18.jpg | DRESS | Dress MET DT11828.jpg | CC0 | DRESS 1.00 | DRESS 1.00 |
| OUTERWEAR_19.jpg | OUTERWEAR | Norma Kamali "Sleeping Bag" coat, 1980-1985.jpg | CC0 | OUTERWEAR 0.76 | OUTERWEAR 0.92 |
| OUTERWEAR_20.jpg | OUTERWEAR | Coat - MET 1995.452 F.jpg | CC0 | OUTERWEAR 0.67 | TOP 0.70 ✗ |
| OUTERWEAR_21.jpg | OUTERWEAR | Coat - MET 2009.300.333a, b.jpg | CC0 | OUTERWEAR 0.99 | OUTERWEAR 0.99 |
| OUTERWEAR_22.jpg | OUTERWEAR | Coat MET 1977.298 F.jpg | CC0 | OUTERWEAR 0.96 | OUTERWEAR 0.85 |
| OUTERWEAR_23.jpg | OUTERWEAR | Coat MET 1986.73.3 F.jpg | CC0 | OUTERWEAR 1.00 | OUTERWEAR 1.00 |
| OUTERWEAR_24.jpg | OUTERWEAR | Coat MET 1988.300 B.jpg | CC0 | OUTERWEAR 0.81 | DRESS 0.65 ✗ |
| OUTERWEAR_25.jpg | OUTERWEAR | Coat MET DT1708.jpg | CC0 | OUTERWEAR 0.88 | OUTERWEAR 0.89 |
| FOOTWEAR_26.jpg | FOOTWEAR | Balenciaga shoes with huge soles, sold at Roppongi Hills shop.jpg | CC0 | FOOTWEAR 0.96 | FOOTWEAR 1.00 |
| FOOTWEAR_27.jpg | FOOTWEAR | Balenciaga shoes with huge soles, sold at Roppongi Hills shop 2.jpg | CC0 | FOOTWEAR 0.99 | FOOTWEAR 0.95 |
| FOOTWEAR_28.jpg | FOOTWEAR | Evening shoes MET CI42.78ab B.jpg | CC0 | FOOTWEAR 1.00 | FOOTWEAR 1.00 |
| FOOTWEAR_29.jpg | FOOTWEAR | Shoes - MET 1978.183a, b.jpg | CC0 | FOOTWEAR 1.00 | FOOTWEAR 1.00 |
| FOOTWEAR_30.jpg | FOOTWEAR | Shoes MET 1976.300.3ab B.jpg | CC0 | FOOTWEAR 1.00 | FOOTWEAR 1.00 |
| ACCESSORY_31.jpg | ACCESSORY | Belt MET 09.21.18.jpg | CC0 | ACCESSORY 0.96 | ACCESSORY 0.99 |
| ACCESSORY_32.jpg | ACCESSORY | Belt MET 32.2.26 no scale.jpg | CC0 | ACCESSORY 0.79 | ACCESSORY 0.96 |
| ACCESSORY_33.jpg | ACCESSORY | Belt MET DP701989.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| ACCESSORY_34.jpg | ACCESSORY | Black stretch woven polyester belt with brown chape.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| ACCESSORY_35.jpg | ACCESSORY | Czech belt - late 19 c - The Center of Traditional Folk Culture of the Middle Urals.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| ACCESSORY_36.jpg | ACCESSORY | Hat MET 29.158.485 S.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| ACCESSORY_37.jpg | ACCESSORY | Hat MET DP-13610-008.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| ACCESSORY_38.jpg | ACCESSORY | Hat MET DP151840.jpg | CC0 | ACCESSORY 1.00 | ACCESSORY 1.00 |
| INNERWEAR_39.jpg | INNERWEAR | Suva brand socks.jpg | CC0 | INNERWEAR 0.97 | INNERWEAR 0.84 |
| INNERWEAR_40.jpg | INNERWEAR | Suva socks.jpg | CC0 | INNERWEAR 1.00 | INNERWEAR 0.99 |
| INNERWEAR_41.jpg | INNERWEAR | Wikimedia Hackathon 2024 - Wikipedia socks and candy table.jpg | CC0 | ACCESSORY 0.83 ✗ | INNERWEAR 0.69 |
| INNERWEAR_42.jpg | INNERWEAR | Underwear MET 69.108.131c CP1.jpg | CC0 | BOTTOM 0.61 ✗ | BOTTOM 0.67 ✗ |
| INNERWEAR_43.jpg | INNERWEAR | Underwear MET 69.108.131f-g CP1.jpg | CC0 | INNERWEAR 0.99 | INNERWEAR 1.00 |
| INNERWEAR_44.jpg | INNERWEAR | Underwear MET CI40.110.14b F.jpg | CC0 | BOTTOM 1.00 ✗ | BOTTOM 1.00 ✗ |
| INNERWEAR_45.jpg | INNERWEAR | Underwear MET CI44.48.11a F.jpg | CC0 | TOP 0.96 ✗ | TOP 0.97 ✗ |
| INNERWEAR_46.jpg | INNERWEAR | Underwear MET CI44.48.11b F.jpg | CC0 | BOTTOM 0.97 ✗ | BOTTOM 0.98 ✗ |
| ACTIVEWEAR_47.jpg | ACTIVEWEAR | Kneeskin.jpg | CC0 | DRESS 0.68 ✗ | DRESS 0.99 ✗ |
| ACTIVEWEAR_48.jpg | ACTIVEWEAR | Northeastern Illinois basketball jersey.jpg | CC0 | ACTIVEWEAR 0.96 | ACTIVEWEAR 0.98 |
| ACTIVEWEAR_49.jpg | ACTIVEWEAR | LegskinSwimsuit.jpg | CC0 | ACTIVEWEAR 1.00 | ACTIVEWEAR 0.93 |
