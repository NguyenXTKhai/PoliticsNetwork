# Social network analysis

## Small world

| Network | n | m | L (exact) | Diameter | C | L random | C random | sigma | L same degrees | C same degrees |
|---|---|---|---|---|---|---|---|---|---|---|
| full | 2130 | 9773 | 3.0575 | 6 | 0.5088 | 3.7019 | 0.0043 | 142.33 | 3.0553 | 0.2257 |
| diplomatic | 1157 | 4981 | 3.0473 | 7 | 0.2151 | 3.5194 | 0.0075 | 33.22 | 2.9784 | 0.2137 |

sigma = (C / C random) / (L / L random) > 1 means small world. Use the diplomatic row as the main evidence: in the full graph most Agreement / Event nodes have exactly two parties that are also linked to each other, so their clustering is 1 by construction and C is inflated. In the diplomatic graph C is about the same as in random graphs with the same degrees, i.e. the clustering comes from the hubs.

## Ranking (diplomatic graph)

| # | pagerank | pagerank_weighted | degree | betweenness | hits_authority | hits_hub |
|---|---|---|---|---|---|---|
| 1 | United States | Israel | United States | United States | Israel | Hamas |
| 2 | Vietnam | United States | Vietnam | Vietnam | Hamas | Israel |
| 3 | Russia | Hamas | Russia | Russia | United States | United States |
| 4 | Israel | Vietnam | Volodymyr Zelenskyy | Volodymyr Zelenskyy | Hezbollah | Hezbollah |
| 5 | Ukraine | Russia | Ukraine | Ukraine | Russia | Joe Biden |
| 6 | Volodymyr Zelenskyy | Ukraine | Donald Trump | Vladimir Putin | Ukraine | Iran |
| 7 | Vladimir Putin | Vladimir Putin | Vladimir Putin | Donald Trump | Taliban | Donald Trump |
| 8 | Donald Trump | Volodymyr Zelenskyy | Israel | Israel | Benjamin Netanyahu | United Kingdom |
| 9 | Phạm Minh Chính | Donald Trump | Tô Lâm | Phạm Minh Chính | Iran | Benjamin Netanyahu |
| 10 | Iran | Iran | Phạm Minh Chính | Tô Lâm | Vietnam | Antony Blinken |
| 11 | Tô Lâm | Tô Lâm | European Union | European Union | Donald Trump | Turkey |
| 12 | European Union | Phạm Minh Chính | Emmanuel Macron | Emmanuel Macron | Egypt | European Union |
| 13 | United Kingdom | People's Republic of China | United Kingdom | United Kingdom | Lebanon | South Africa |
| 14 | Emmanuel Macron | European Union | Iran | Sergey Lavrov | Vladimir Putin | France |
| 15 | People's Republic of China | Emmanuel Macron | Joe Biden | People's Republic of China | United Arab Emirates | United Arab Emirates |

Spearman correlation of the rankings

| | pagerank | pagerank_weighted | degree | betweenness | hits_authority | hits_hub |
|---|---|---|---|---|---|---|
| pagerank | 1.0 | 0.979 | 0.812 | 0.788 | 0.761 | 0.525 |
| pagerank_weighted | 0.979 | 1.0 | 0.791 | 0.779 | 0.727 | 0.501 |
| degree | 0.812 | 0.791 | 1.0 | 0.922 | 0.743 | 0.751 |
| betweenness | 0.788 | 0.779 | 0.922 | 1.0 | 0.65 | 0.655 |
| hits_authority | 0.761 | 0.727 | 0.743 | 0.65 | 1.0 | 0.626 |
| hits_hub | 0.525 | 0.501 | 0.751 | 0.655 | 0.626 | 1.0 |

PageRank of Vietnam: {'all': 2, 'en': 160, 'vi': 1} (en / vi = only sentences of that language)

Closest to Vietnam (personalized PageRank): United States, Russia, Israel, People's Republic of China, European Union, Australia, Japan, Thailand, United Kingdom, Ukraine, South Korea, Hamas, India, Singapore, Brazil

## Communities (full graph, Louvain)

Best of 20 runs: modularity 0.4004; agreement between runs: ARI 0.526 (min 0.294).

| Community | Size | Internal links | In network core | Nucleus |
|---|---|---|---|---|
| C1 | 548 | 63% | 6 | Vietnam, Tô Lâm, Phạm Minh Chính, Australia, People's Republic of China |
| C2 | 465 | 54% | 8 | Ukraine, Russia, United Kingdom, European Union, France |
| C3 | 298 | 60% | 9 | Israel, United States, Hamas, Iran, Hezbollah |
| C4 | 289 | 58% | 10 | Vladimir Putin, Volodymyr Zelenskyy, Donald Trump, Joe Biden, Emmanuel Macron |
| C5 | 274 | 59% | 0 | United Nations, World Health Organization, UNESCO, International Telecommunication Union, International Bank for Reconstruction and Development |
| C6 | 126 | 44% | 2 | Antony Blinken, Sergey Lavrov, Wang Yi, Marco Rubio, Dmytro Kuleba |
| C7 | 41 | 49% | 0 | Ireland, Slovenia, European Council summit, Aleksandar Vučić, Kosovo |
| C8 | 37 | 42% | 0 | Lương Cường, Chile, Argentina, Peru, International Monetary Fund |
| C9 | 30 | 45% | 0 | Azerbaijan, Georgia, European Parliament, Tony Blair, Muammar Gaddafi |
| C10 | 20 | 41% | 0 | Bangladesh, Myanmar, Aung San Suu Kyi, Muhammad Hasan Mahmud, Abul Hassan Mahmood Ali |
| C11 | 2 | 67% | 0 | Wiliame Katonivere, Frank Bainimarama |

## Network core (k-core of the diplomatic graph)

k = 18, 35 entities (2.9% of nodes), density 0.679 (whole graph 0.00705); 61% of all links touch the core.

United States, Vietnam, Russia, Volodymyr Zelenskyy, Ukraine, Donald Trump, Vladimir Putin, Israel, Tô Lâm, European Union, Emmanuel Macron, United Kingdom, Iran, Joe Biden, People's Republic of China, Antony Blinken, Benjamin Netanyahu, Sergey Lavrov, Ursula von der Leyen, France, Recep Tayyip Erdoğan, Saudi Arabia, Australia, Germany, Turkey, India, Hamas, Japan, Egypt, Italy, United Arab Emirates, Narendra Modi, Qatar, Canada, Rishi Sunak
