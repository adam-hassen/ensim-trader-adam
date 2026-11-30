# Rapport — ENSIM Trade Center (trader automatique)

Adam Hassen · TP2 Business Intelligence · trader `adamhassen`

## 1. Ce que j'ai optimisé (et ce que j'ai sacrifié)

L'objectif n'est pas « la valeur finale la plus haute à tout prix » mais un compromis
**rendement / risque / comparaison aux baselines** (trader, acheteur et vendeur aléatoires) :

| Critère | Choix |
|---|---|
| Rendement | Battre les 3 baselines et le « ne rien faire » |
| Risque | Un drawdown (baisse depuis le plus haut) plus faible que « ne rien faire » : la stratégie vend quand c'est cher, donc garde du cash quand le marché est haut |
| **Robustesse** | Une stratégie qui marche sur des marchés que je n'ai pas vus, pas seulement sur l'historique qui m'a servi à la choisir |
| **Différence** | Ne pas jouer exactement la même règle que le reste de la classe : beaucoup de traders utiliseront une simple moyenne mobile |
| Explicabilité | Deux avis lisibles (un écart à la moyenne, une prévision de cycle), chaque décision expliquée en une phrase dans le journal |

Sacrifié : je renonce aux gros paris directionnels. La stratégie est contrariante, elle « rate »
une partie des grandes tendances longues (elle a vendu tout son B alors que B est passé de 8 à 12),
et sur l'historique observé elle gagne moins que ma version v2 (section 4) : j'ai choisi la
robustesse sur des marchés inconnus plutôt que le meilleur score sur des données déjà vues.

## 2. Analyse du marché

- 392 ticks observés (8 sept. → 29 nov. 2026), 3 produits : A ≈ 4,2–5,9 ; B 8,4 → 12,6 ; C 3,0 → 0,8.
- **Des cycles réguliers** (autocorrélation des prix détendancés) : A se répète environ tous les
  48 ticks, B tous les 96, C tous les 24. Plus une dérive lente : B monte, C baisse.
- **La formule de prix est publique** (`market_tick.py` de l'organisateur), seuls ses paramètres sont
  secrets : `prix = ½ × tendance(t) + ½ × prix précédent × (1 + sensibilité × demande moyenne)`, × bruit.
  Le prix est donc **ramené à moitié vers sa tendance à chaque tick** : un écart à la valeur normale
  est temporaire. C'est exactement ce que la mean-reversion exploite.
- Départ : 1000 de cash et 1000 unités de chaque produit. Le cash est la ressource rare (≈ 6 % de la
  valeur de départ) : la plupart des achats doivent être financés par des ventes.
- **La décision est un flux** : à chaque tick le marché échange `100 × signal` unités. Une position
  maintenue se cumule tick après tick.

## 3. Le signal : deux avis, moitié-moitié (version v3)

### Avis 1 : retour à la moyenne, autour de 3 moyennes mobiles

```
pour chaque horizon h dans {15, 30, 60} ticks :
    écart_h  = (prix − EMA_h(prix)) / prix
    signal_h = borne(−écart_h × 10, −1, +1)
signal_EMA = moyenne(signal_15, signal_30, signal_60)
```

Prix au-dessus de sa « valeur normale » → je vends ; en dessous → j'achète. Trois horizons parce
que les produits n'ont pas la même longueur de cycle (24, 48, 96 ticks).

### Avis 2 : la formule du marché, recalibrée

La forme de la tendance est publique dans `market_tick.py` :
`T(t) = (base + dérive × t) × (1 + amplitude × sin(2π t / période + phase))`. Seuls les chiffres
sont secrets. Développée, elle s'écrit `a + b·t + c·sin + d·cos + e·t·sin + f·t·cos` : pour une
période donnée, c'est une régression linéaire. Je teste 45 périodes de 10 à 260 ticks et je garde
celle qui colle le mieux aux 300 derniers prix (moindres carrés), comme on calibre un modèle en
actuariat.

```
modèle      = meilleure période + coefficients, qualité R²
horizon     = période / 8 ticks
prévision   = moyenne de la tendance du modèle sur l'horizon
signal_cycle = borne((prévision − prix) / prix × 20, −1, +1)
```

Sur les vrais prix, le modèle retrouve **47 ticks pour A, 99 pour B, 24 pour C**, avec un R² de 0,98
à 0,998 : il explique presque tout le mouvement. Une moyenne mobile réagit toujours en retard sur un
cycle ; le modèle anticipe le prochain sommet ou le prochain creux.

### Décision finale

```
signal = 0,5 × signal_EMA + 0,5 × signal_cycle     (borné à [−1, +1])
si le modèle colle mal (R² < 0,5) ou s'il y a moins de 40 prix : signal = signal_EMA seul
```

Exemple au tick 397 : C n'est que 2,2 % sous sa moyenne (signal EMA +0,19), mais le modèle voit
qu'il sort du creux de son cycle de 24 ticks (signal cycle +1) : la décision finale est +0,60.

Les ventes sont plafonnées par le stock détenu (on ne vend pas ce qu'on n'a pas) et les achats par
le cash (garde-fou budget fourni : 50 de réserve).

**Pourquoi c'est différent du reste de la classe** : la règle « acheter sous la moyenne mobile »
est la réponse la plus courante, y compris quand on demande à une IA. Quand beaucoup de traders la
jouent, ils achètent et vendent en même temps et déplacent le prix contre eux (le prix dépend de la
demande moyenne). Mon deuxième avis ne réagit pas au prix passé mais à la forme du cycle : il agit
plus tôt, avant la foule.

## 4. Comment j'ai choisi (et ce que j'ai rejeté)

### 4.1 Backtest sur l'historique réel

Rejeu avec le vrai mécanisme : 1000 cash + 1000 unités, exécution au prix du tick, décision calculée
**uniquement avec les prix jusqu'au tick précédent** (le marché lit mon fichier avant de calculer le
nouveau prix).

| Signal | Valeur finale | Drawdown max |
|---|---|---|
| Ne rien faire | 19 932 | 17,8 % |
| EMA30, échelle 15 (ma 1ʳᵉ version) | 48 971 | 7,3 % |
| 3 EMA 15/30/60, échelle 10 (v2) | 43 680 | 10,6 % |
| **3 EMA + modèle de cycle (v3, version finale)** | **38 928** | **11,2 %** |

(Rejeu jusqu'au tick 397.) Sur cet historique, v1 et v2 font mieux que v3. Mais c'est cet
historique qui m'a servi à régler v1 et v2 : ce résultat est optimiste pour elles par construction.
Et le modèle de cycle a besoin de 40 prix avant de servir, il est donc absent du début du rejeu. Sur
les 150 derniers ticks, quand il a assez d'historique, v3 gagne un peu plus que v2 (+29,8 % contre
+28,9 %).

Erreur de méthode corrigée : mon premier backtest calculait la décision avec le prix du tick même
où elle était exécutée (il « voyait » le prix avant d'agir). Corrigé avec le décalage d'un tick ;
sur ces données le résultat a peu changé (47 434 → 48 971), mais le test est maintenant honnête.

### 4.2 Test de robustesse : 300 marchés jamais vus, avec une classe simulée (`scripts/robustness.py`)

Comme les paramètres réels sont secrets, j'ai généré 300 marchés avec **la même formule que
l'organisateur** et des paramètres tirés au hasard (cycles de 12 à 220 ticks, amplitude 0–25 %,
dérive −60 % à +80 %, bruit 0,5–3 %, sensibilité à la demande 0–8 %). Pour chaque marché : 400 ticks
d'historique observable, puis 400 ticks de jeu en partant de 1000/1000. C'est une simulation de
Monte-Carlo.

**La foule est simulée aussi** : 20 camarades par marché, dont 0 à 85 % de « clones » qui jouent une
moyenne mobile (fenêtres et force tirées au hasard), jusqu'à 20 % qui suivent la tendance, le reste
au hasard ou inactif, plus les 3 baselines de l'organisateur. Leurs ordres font bouger le prix,
comme dans le vrai marché.

| Stratégie | Rendement médian | 10 % pires marchés | Bat « ne rien faire » | Drawdown médian | Drawdown 10 % pires | Médiane quand > 50 % de clones |
|---|---|---|---|---|---|---|
| Ne rien faire | +3,8 % | −15,8 % | — | 20,7 % | 30,2 % | +4,3 % |
| Momentum 5 ticks | +2,5 % | −45,4 % | 45 % | 19,3 % | 50,8 % | −6,2 % |
| EMA30 seule (v1) | +48,3 % | −15,5 % | 81 % | 14,3 % | 26,4 % | +48,9 % |
| 3 EMA 15/30/60 (v2) | +57,6 % | −8,1 % | 87 % | 13,7 % | 23,6 % | +57,3 % |
| **3 EMA + modèle de cycle (v3)** | **+81,4 %** | **+28,4 %** | **100 %** | **8,7 %** | **14,0 %** | **+75,4 %** |

La v3 est meilleure sur **tous** les critères : elle gagne plus, même ses 10 % pires marchés
restent positifs (+28 %), elle bat « ne rien faire » dans les 300 marchés, et son risque est
presque divisé par deux. Elle reste devant quand la classe est pleine de clones (114 marchés sur
300).

Ce que j'ai aussi essayé et rejeté :
- **Suivre la tendance (momentum)** : perd dans plus de la moitié des marchés, jusqu'à −45 %.
- **Jouer contre la foule** (lire les décisions publiques des autres et prendre l'inverse) : dans la
  simulation, la foule joue surtout le retour à la moyenne, qui a raison ; aller contre elle
  divisait le rendement par deux. Abandonné.
- **Viser une position cible** au lieu d'un flux d'ordres : moins de risque en théorie, mais elle
  coupait les allers-retours qui font le gain (rendement médian ≈ +5 %). Abandonné.
- **Le modèle de cycle seul** : bon mais moins régulier que le mélange ; la part 50/50 et l'échelle
  20 sont les meilleures des 6 combinaisons testées, sur des marchés différents de ceux du tableau.

## 5. Limites

- **Effet de foule** : si toute la classe joue la même idée, l'écart que j'exploite se réduit. La
  partie « cycle » limite ce risque, elle ne le supprime pas.
- **Changement de régime** : si les paramètres cachés changent en cours de jeu (nouvelle période,
  tendance forte), le modèle se trompe jusqu'à ce que 300 nouveaux prix le recalibrent ; le filtre
  R² < 0,5 le coupe s'il colle mal.
- **Départ tardif** : je commence au tick 397 ; mon classement dépend du temps qui reste.
- **Simulation ≠ réalité** : les 300 marchés utilisent la vraie formule, mais mes camarades réels
  peuvent jouer autrement que mes « clones ».

## 6. Dashboard (`docs/index.html`) — comment il sert la décision

| Bloc | Question de décision | Pourquoi ce graphique |
|---|---|---|
| 1 · Performance vs 3 baselines | « Fais-je mieux que le hasard ? » | Courbes sur le même axe : l'écart se lit directement |
| 2 · Risque (drawdown) | « Le gain vient-il avec des trous profonds ? » | Aire sous zéro : la profondeur des baisses saute aux yeux |
| Backtest + Robustesse | « Ma règle est-elle fiable ? » | Courbe pour l'historique, tableau pour 300 marchés (des chiffres exacts à comparer) |
| 3 · Signal par produit | « Pourquoi vendre A et acheter C maintenant ? » | Prix + 3 EMA pour l'écart, et les pastilles du modèle : période détectée, R², prix attendu, part de chaque avis |
| 4 · Journal | « Qu'ai-je fait à chaque tour, et pourquoi ? » | Tableau daté avec une phrase d'explication par produit |

Usage : je regarde d'abord le signal du produit ; si le journal montre qu'un signal a été limité
par le cash ou le stock, je le vois avant de changer les réglages.

## 7. Le rôle de mon jugement

Automatiser ne me retire pas de la boucle : mon jugement est dans la conception de la règle (les
deux avis, leur poids, les garde-fous) et dans sa surveillance. Deux règles de reprise en main :

- Si le drawdown réel dépasse celui des 10 % pires marchés simulés (**≈ 14 %**), c'est le signe que
  le marché ne ressemble plus à ce que j'ai testé : je repasse en manuel (`decision.json` à 0) le
  temps de comprendre.
- Si le R² d'un produit passe sous 0,5 plusieurs passages de suite (visible sur le dashboard), je
  regarde si un nouveau cycle est apparu avant de laisser le modèle reprendre la main.


