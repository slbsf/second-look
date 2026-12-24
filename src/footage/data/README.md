# Place names

`places.tsv` holds 5,116 towns and cities with more than 5,000 people in Armenia,
Azerbaijan, Belarus, Estonia, Georgia, Kazakhstan, Kyrgyzstan, Latvia, Lithuania, Moldova,
Poland, Russia and Ukraine. The columns are: name, country, latitude, longitude, population,
Ukrainian names, Russian names, names in Latin letters.

The data comes from [GeoNames](https://www.geonames.org/), licensed under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), through the package
[geonamescache](https://pypi.org/project/geonamescache/) 3.0.2. It was changed: spellings
were picked out by language and city districts were left out. Countries are assigned as in
GeoNames.

`ordinary_words.txt` lists the forms of these names that are also ordinary words. It was
made with the hunspell spelling dictionaries for Ukrainian, Russian and English.

Both files are written by `tools/build_places.py`.
