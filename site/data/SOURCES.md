# poly-fit · Image credits

These credits cover the working images, polygonal reconstructions and replays. Titles in the gallery are short study labels. The rights to each input remain separate from the code. No claim to original U.S. Government works. No person or institution shown here endorses this project.

## Featured collection

The [author](https://github.com/Rusching) selected twelve examples for the opening gallery. These images are separate from the measured study below. The MIT software license does not grant rights to these photographs or the associated visual material.

- **Photography by Rusching. All rights reserved.** `demo-b1` and `demo-b2` were photographed at Bryce Canyon, `demo-salt` near Salt Lake, `demo-zion` in Zion and `demo-neon` in Miami. The gallery includes low-resolution working copies with a 512 px long side and their polygonal reconstructions. The author retains the rights to the photographs.
- **AI-generated images.** Vermilion Profile (`demo-red`), Half Light (`demo-noir`), Flamingo (`demo-pink`), Coral Steps (`demo-stairs`), Fuji at Dawn (`demo-fuji`), Lemon & Blue (`demo-lemon`) and Little Bandit (`demo-kit`) were generated with OpenAI image generation. The gallery runs the same RGB fitting process on these inputs as on the photographs. The photographic raccoon in the study is a separate input.

## Study photographs

| ID | Original and credit | Source terms | Preparation |
| --- | --- | --- | --- |
| `collins` | [Eileen Collins](https://flic.kr/p/r9qvLn), NASA, via [scikit-image](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut) | Public domain | From 512 × 512, take 228 × 228 at (110, 2), then resize to 512 × 512 |
| `hopper` | [Grace Hopper, 1984](https://commons.wikimedia.org/wiki/File:Grace_Hopper.jpg), U.S. Navy, via [Matplotlib](https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg) | U.S. Government work, public domain in the U.S. | From 512 × 600, take 384 × 512 at (64, 0) |
| `chelsea` | [Chelsea](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.chelsea), Stefan van der Walt | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | 451 × 300 to 512 × 341 |
| `raccoon` | [Raccoon, Procyon lotor](https://commons.wikimedia.org/wiki/File:Raccoon_procyon_lotor.jpg), Judy Weggelaar, via the [SciPy face dataset](https://docs.scipy.org/doc/scipy/reference/generated/scipy.datasets.face.html) | Author released into public domain | 1024 × 768 to 512 × 384 |
| `arch` | [Morning Light at the Gateway Arch](https://www.nps.gov/common/uploads/structured_data/A6BB26F2-E35A-F940-E65C458BC5784713.jpg), NPS Photo / Sue Ford | [NPS](https://www.nps.gov/aboutus/publications.htm), U.S. Government work | 4608 × 2592 to 512 × 288 |
| `pavilion` | [IMG_2143](https://www.flickr.com/photos/danielbuechele/6061409035/), [Daniel Büchele](https://www.flickr.com/photos/danielbuechele/), via [scikit-learn, china.jpg](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/datasets/images/README.txt) | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) | 640 × 427 to 512 × 342 |
| `rainier` | [Mount Rainier at sunset](https://www.nps.gov/common/uploads/structured_data/3C7C68E6-1DD8-B71B-0B42E9A3C7ECA52D.jpg), NPS Photo / Emily Brouwer | [NPS](https://www.nps.gov/aboutus/publications.htm), U.S. Government work | 5184 × 3456 to 512 × 341 |
| `cathedral` | [Cathedral Peak and Lake in Autumn](https://www.nps.gov/common/uploads/structured_data/3C84C3C0-1DD8-B71B-0BFF90B64283C3D8.jpg), NPS / Cindy Jacoby | [NPS](https://www.nps.gov/aboutus/publications.htm), U.S. Government work | 2880 × 1920 to 512 × 341 |
| `dahlia` | [flower.jpg](https://www.flickr.com/photos/vultilion/6056698931/), [scikit-learn](https://github.com/scikit-learn/scikit-learn/blob/main/sklearn/datasets/images/README.txt) credits [danielbuechele](https://www.flickr.com/photos/danielbuechele/) and links to [Vultilion](https://www.flickr.com/people/vultilion/) | [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/) | 640 × 427 to 512 × 342 |
| `espresso` | [Coffee cup](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.coffee), Rachel Michetti, courtesy of Pikolo Espresso Bar | [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) | 600 × 400 to 512 × 341 |

The two Flickr inputs use the historical [scikit-learn distribution credits](https://raw.githubusercontent.com/scikit-learn/scikit-learn/main/sklearn/datasets/images/README.txt). The flower entry names danielbuechele but links Vultilion's account and photo. We reproduce both references because we could not independently resolve the difference. The NPS credits are from the [NPS parks API](https://www.nps.gov/subjects/developer/api-documentation.htm) for parks JEFF, MORA and YOSE, matched by original file ID.

## Original geometric studies

`sail` (Fair wind, 512 × 384) and `fox` (Red fox, 512 × 512) were drawn with geometric SVG paths for this project. Their editable originals are in `corpus/sail.svg` and `corpus/fox.svg`. They carry no third-party imagery. The source paths are withheld from the fitting process.

## Input convention

The fixed inputs are the twelve 8-bit RGB PNGs in `site/gallery`. The photographs were decoded with ImageMagick, cropped as listed above, sampled at a longest side of 512, and stripped of metadata. Crop coordinates are top-left pixel offsets. The illustrations were rasterized at high density and reduced to the same working scale. Gallery fits use area-averaged colors over fitted polygons. The two CC BY photographs were resized and transformed into polygonal approximations.

The experiment uses these exact PNGs, so rebuilding does not need the network. `corpus/rgb.csv` contains SHA-256 hashes over uncompressed RGB bytes in row-major order. The original input IDs, representative contours and display order are fixed in `corpus/manifest.json`. Contours are sparse visual judgments in working-image coordinates. Each polyline represents a selected structural boundary. They do not exhaustively label each edge. They are used only for post-hoc measurement. Difficulty labels describe the chosen examples and do not predict solver outcomes.
