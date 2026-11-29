# ensim-trader-adam — TP2 ENSIM Trade Center

Trader automatique pour le marché simulé du cours de Business Intelligence (ENSIM).

**Dashboard :** https://adam-hassen.github.io/ensim-trader-adam/ ·
**Ma décision (lue par le marché) :** https://raw.githubusercontent.com/adam-hassen/ensim-trader-adam/main/decision.json

## Ce que fait le repo

```
marché de l'organisateur (prix, mes avoirs, classement)
        │  toutes les 30 min — .github/workflows/auto_decide.yml
        ▼
scripts/algorithm.py   signal par produit -> décision dans [-1, +1]
        │
        ├── decision.json            lu par le marché à chaque tick (+1 = acheter 100 unités, −1 = vendre 100)
        └── docs/data/*.json         journal, performance, signaux, backtest -> docs/index.html
```

**Signal** : mean-reversion autour de 3 moyennes mobiles (15, 30 et 60 ticks). Si un produit est
plus cher que sa valeur normale, je vends ; moins cher, j'achète. Jamais plus que ce que je possède,
et toujours au moins 50 de cash en réserve. Détails et justification dans [REPORT.md](REPORT.md).

| | Valeur finale (historique réel) | Drawdown max | Bat « ne rien faire » sur 300 marchés simulés |
|---|---|---|---|
| Ne rien faire | 19 932 | 17,8 % | — |
| Ma stratégie | 42 183 | 10,6 % | 88 % |

## Fichiers

| Fichier | Rôle |
|---|---|
| `decision.json` | ma décision actuelle, lue par le marché |
| `scripts/algorithm.py` | le signal + les fichiers du dashboard |
| `scripts/robustness.py` | test de robustesse sur 300 marchés simulés (Monte-Carlo) |
| `.github/workflows/auto_decide.yml` | exécution toutes les 30 min |
| `docs/index.html` | dashboard de décision · `docs/sanity.html` : test des URLs |
| `REPORT.md` | rapport |

## Lancer en local

```bash
pip3 install requests
python3 scripts/algorithm.py          # écrit decision.json et docs/data/
python3 scripts/robustness.py         # refait le test de robustesse (~10 s)
python3 -m http.server 8000 -d docs   # dashboard sur http://localhost:8000
```

Tant que l'organisateur ne m'a pas inscrit, il n'existe pas de fichier d'avoirs pour moi : le
script écrit alors une décision à 0 (attente) et construit quand même le dashboard.
