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
| Simplicité | 2 réglages (les horizons des moyennes et l'échelle) pour pouvoir expliquer chaque décision |

Sacrifié : je renonce aux gros paris directionnels. La stratégie est contrariante, elle « rate »
une partie des grandes tendances longues (elle a vendu tout son B alors que B est passé de 8 à 12),
et sur l'historique observé elle gagne un peu moins que ma première version (section 4) : j'ai
choisi la robustesse plutôt que le meilleur score sur des données déjà vues.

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

## 3. Le signal : mean-reversion autour de 3 moyennes mobiles

```
pour chaque horizon h dans {15, 30, 60} ticks :
    écart_h  = (prix − EMA_h(prix)) / prix
    signal_h = borne(−écart_h × 10, −1, +1)
signal = moyenne(signal_15, signal_30, signal_60)
```

Prix au-dessus de sa « valeur normale » → je vends ; en dessous → j'achète. Un écart de 10 % donne
le signal maximal. Les ventes sont plafonnées par le stock détenu (faisabilité : on ne vend pas ce
qu'on n'a pas) et les achats par le cash (garde-fou budget fourni : 50 de réserve).

**Pourquoi trois horizons et pas un seul** : les trois produits n'ont pas la même longueur de cycle
(24, 48, 96 ticks) et la prochaine partie peut en avoir d'autres. Une moyenne sur 30 ticks est réglée
pour un cycle ; la moyenne de trois horizons fonctionne sur tous, sans avoir à deviner le bon.

## 4. Comment j'ai choisi (et ce que j'ai rejeté)

### 4.1 Backtest sur l'historique réel

Rejeu avec le vrai mécanisme : 1000 cash + 1000 unités, exécution au prix du tick, décision calculée
**uniquement avec les prix jusqu'au tick précédent** (le marché lit mon fichier avant de calculer le
nouveau prix).

| Signal | Valeur finale | Drawdown max |
|---|---|---|
| Ne rien faire | 19 932 | 17,8 % |
| EMA30, échelle 15 (ma 1ʳᵉ version) | 48 971 | 7,3 % |
| **3 EMA 15/30/60, échelle 10 (version finale)** | **42 183** | **10,6 %** |

Sur cet historique, ma première version fait mieux. Mais c'est l'historique qui m'a servi à la
choisir : ce résultat est optimiste par construction.

Erreur de méthode corrigée : mon premier backtest calculait la décision avec le prix du tick même
où elle était exécutée (il « voyait » le prix avant d'agir). Corrigé avec le décalage d'un tick ;
sur ces données le résultat a peu changé (47 434 → 48 971), mais le test est maintenant honnête.

### 4.2 Test de robustesse : 300 marchés jamais vus (`scripts/robustness.py`)

Comme les paramètres réels sont secrets, j'ai généré 300 marchés avec **la même formule que
l'organisateur** et des paramètres tirés au hasard (cycles de 12 à 220 ticks, amplitude 0–25 %,
dérive −60 % à +80 %, bruit 0,5–3 %, camarades modélisés comme des traders aléatoires). Pour chaque
marché : 400 ticks d'historique observable, puis 400 ticks de jeu en partant de 1000/1000 — c'est
une simulation de Monte-Carlo.

| Stratégie | Rendement médian | 10 % pires marchés | Bat « ne rien faire » | Drawdown médian | Drawdown 10 % pires |
|---|---|---|---|---|---|
| Ne rien faire | +3,7 % | −16,4 % | — | 21,8 % | 30,8 % |
| Momentum 5 ticks | +0,2 % | −48,0 % | 45 % | 20,3 % | 55,1 % |
| EMA30 seule (v1) | +56,0 % | −11,2 % | 84 % | 14,6 % | 25,4 % |
| **3 EMA 15/30/60 (finale)** | **+65,0 %** | **−6,7 %** | **88 %** | **14,2 %** | **22,8 %** |

La version finale est meilleure sur **tous** les critères quand le marché est inconnu : rendement
médian, pires cas, fréquence de victoire, risque. J'ai aussi testé un filtre de tendance (acheter
moins quand le prix chute durablement) : il dégradait les pires cas, je l'ai abandonné. Le
momentum (suivre la tendance) perd dans plus de la moitié des marchés et peut perdre 48 % : rejeté.
Échelle choisie entre 5 et 25 : 10 donne le meilleur compromis rendement médian / pires cas.

## 5. Limites (à lire honnêtement)

- **Le backtest réel est optimiste** (stratégie choisie en regardant ces données) ; le test de
  robustesse l'est moins, mais il suppose que la formule ne change pas et que les camarades jouent
  au hasard. En vrai, beaucoup ont aussi des stratégies de mean-reversion : leurs ordres vont dans le
  même sens que les miens et réduisent l'écart que j'exploite (effet de foule).
- **Je démarre tard** (≈ tick 392) avec 1000/1000 : je ne profite pas des cycles déjà passés, et
  mon classement final dépend de la durée restante.
- **Rupture de régime** : si le cycle disparaît ou si une tendance devient forte et durable (C
  continue de chuter), la stratégie achète « trop tôt ». Dans ~12 % des marchés simulés elle fait
  moins bien que « ne rien faire ». Le garde-fou cash limite la casse sans l'éliminer.
- Les décisions sont recalculées toutes les 30 min alors que le marché tique quelques fois par jour :
  sans effet (le marché ne lit que la dernière version), mais une panne du workflow laisse une
  décision ancienne active — le dashboard affiche l'heure de la dernière mise à jour.
- Transparence : j'ai lu le code public de l'organisateur pour comprendre la formule et les règles
  d'exécution. Je n'ai **pas** utilisé de paramètres secrets : tout vient des prix observés.

## 6. Dashboard (`docs/index.html`) — comment il sert la décision

| Bloc | Question de décision | Pourquoi ce graphique |
|---|---|---|
| 1 · Performance vs 3 baselines | « Fais-je mieux que le hasard ? » | Courbes sur le même axe : l'écart se lit directement |
| 2 · Risque (drawdown) | « Le gain vient-il avec des trous profonds ? » | Aire sous zéro : la profondeur des baisses saute aux yeux |
| Backtest + Robustesse | « Ma règle est-elle fiable ? » | Courbe pour l'historique, tableau pour 300 marchés (des chiffres exacts à comparer) |
| 3 · Signal par produit | « Pourquoi vendre A et acheter C maintenant ? » | Prix + 3 EMA : on voit l'écart que le signal mesure |
| 4 · Journal | « Qu'ai-je fait à chaque tour, et pourquoi ? » | Tableau daté avec une phrase d'explication par produit |

Usage : je regarde d'abord le signal du produit ; si le journal montre qu'un signal a été limité
par le cash ou le stock, je le vois avant de changer les réglages. Si le drawdown réel dépasse
celui des 10 % pires marchés simulés (≈ 23 %), c'est le signe d'un changement de régime : je
repasse en manuel (`decision.json` à 0).

## 7. Rôle du jugement humain

L'automatisation déplace mon jugement dans la conception : choix du modèle (tendance + cycle),
rejet du momentum et du filtre de tendance, choix de la robustesse plutôt que du meilleur score
sur l'historique, plafonds de faisabilité, et lecture du dashboard pour décider de reprendre la
main. Je peux à tout moment éditer `decision.json` à la main.

## 8. À compléter avant le rendu

- Mon rang réel et ma valeur vs les baselines après quelques jours (`docs/data/performance.json`).
- Une phrase sur ce que le journal de décisions montre sur une journée réelle.
