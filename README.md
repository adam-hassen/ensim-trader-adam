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

**Signal (v3)** : deux avis, moitié-moitié.
1. Retour à la moyenne autour de 3 moyennes mobiles (15, 30 et 60 ticks) : plus cher que sa valeur
   normale, je vends ; moins cher, j'achète.
2. Un modèle du cycle de chaque produit : la forme de la tendance est publique dans le code de
   l'organisateur, j'en recalibre les chiffres secrets sur les prix (moindres carrés) et je regarde
   où va la tendance. Il retrouve des cycles de 47, 99 et 24 ticks (R² > 0,98).

Jamais plus que ce que je possède, et toujours au moins 50 de cash en réserve. Détails et
justification dans [REPORT.md](REPORT.md).

Sur 300 marchés simulés avec la formule de l'organisateur et une classe de 20 traders (dont
beaucoup jouent la même moyenne mobile) :

| | Rendement médian | 10 % pires marchés | Bat « ne rien faire » | Drawdown médian |
|---|---|---|---|---|
| Ne rien faire | +3,8 % | −15,8 % | — | 20,7 % |
| 3 moyennes mobiles seules (v2) | +57,6 % | −8,1 % | 87 % | 13,7 % |
| **Ma stratégie (v3)** | **+81,4 %** | **+28,4 %** | **100 %** | **8,7 %** |

## Fichiers

| Fichier | Rôle |
|---|---|
| `decision.json` | ma décision actuelle, lue par le marché |
| `scripts/algorithm.py` | le signal + les fichiers du dashboard |
| `scripts/robustness.py` | test de robustesse sur 300 marchés simulés avec une classe de traders (Monte-Carlo) |
| `.github/workflows/auto_decide.yml` | exécution toutes les 30 min |
| `docs/index.html` | dashboard de décision · `docs/sanity.html` : test des URLs |
| `REPORT.md` | rapport |

## Lancer en local

```bash
pip3 install requests numpy
python3 scripts/algorithm.py          # écrit decision.json et docs/data/
python3 scripts/robustness.py         # refait le test de robustesse (~10 min pour 150 marchés)
python3 -m http.server 8000 -d docs   # dashboard sur http://localhost:8000
```

