# Régulation de la tension

### Pourquoi réguler la tension ?

La tension livrée aux consommateurs doit rester proche de sa valeur nominale (20 kV). Trop basse, les moteurs chauffent et les appareils s'arrêtent ; trop haute, le matériel s'abîme. Or elle baisse naturellement quand la charge augmente. Les consommateurs demandent plus de puissance (P = U × I) et, la tension étant à peu près imposée, c'est le courant I qui augmente. Ce courant traverse la résistance R du réseau, qui est fixe, et y provoque une chute de tension R × I. La tension qui reste pour les consommateurs, U_source − R × I, est donc d'autant plus basse que le courant est élevé (le soir, en hiver avec le chauffage) : à prise fixe, elle perd environ 1 kV entre une nuit d'été et un soir d'hiver. On régule donc en changeant la prise du transformateur (environ 0,25 kV par prise) : on la monte quand la tension est trop basse, on la descend quand elle est trop haute.

## Modèle de simulation de la tension
La tension de sortie U_HTA ne dépend pas directement du jour : 
Elle découle d’une chaîne de calcul. L’heure fait varier la charge et la tension du réseau (courbe type de la journée P(h), avec un creux la nuit et une pointe le soir).
Le jour fait varier la charge selon la saison S(jour)
Cette variation est représentée par un facteur allant de 0 à 1 : plus ce facteur est élevé, plus il y a de charge sur le réseau. Par exemple, en hiver, le facteur est maximal (1) : le chauffage électrique fait monter la consommation, la charge est élevée et la tension baisse davantage. En été, le facteur est plus faible (0,6) : la charge est environ 40 % plus basse et la chute de tension est moins marquée.

. La prise du régleur ajuste le rapport de transformation (1,25 % par prise, 0,25 kV environ). 

Le modèle complet ajoute deux petits aléas lents, qui rendent chaque journée différente :

$$
\begin{aligned}
I_{\text{charge}} = 950 \times P(h) \times S(\text{jour}) \quad \text{(en A)}   \\
\\
U_{HTB} = 64 - 2 \times P(h) \quad \text{(en kV)}       \\
\\
U_{HTA} = 20 \times \frac{U_{HTB}}{63} \times \left(1 + 0.0125 \times (\text{prise} - 9)\right) - 0.001 \times I_{\text{charge}}    \text{   (en kV)}
\end{aligned}
$$

Pour démarrer,  : plus d’aléas, saison figée en hiver (S = 1), tension amont fixée à 63 kV, et courbe de journée réduite à 4 points (4 h : 0,45 ; 9 h : 0,85 ; 19 h : 1,00). Il ne reste que l’heure et la prise comme variables, et l’écart avec le modèle complet reste inférieur à une prise (de −0,12 à +0,32 kV sur la journée). Cette version garde l’essentiel : la tension baisse quand la charge monte, et il faut remonter la prise pour compenser.

$$
\begin{aligned}
I_{\text{charge}} = 950 \times P_4(h) \quad \text{(en A)}\\
U_{HTA} = 20 \times \left(1 + 0{,}0125 \times (\text{prise} - 9)\right) - 0{,}001 \times I_{\text{charge}} \quad \text{(en kV)}
\end{aligned}
$$

## Contexte

BUT GEII 3, module « Python et cybersécurité pour l'industrie » (2026).
Auteurs : *à compléter*.

Le projet représente un système industriel simple, la régulation de tension d'un poste HTB/HTA,
piloté par un automate Modbus TCP et supervisé par une IHM Node-RED. Il sert ensuite à montrer
qu'un protocole industriel sans authentification comme Modbus accepte les ordres de n'importe quel
poste du réseau.

## Architecture

```mermaid
flowchart LR
    IHM["IHM Node-RED<br/>http://127.0.0.1:1880/dashboard/regulation"] -- "Modbus TCP : lecture / écriture" --> PLC["Automate simulé<br/>plc/server.py<br/>port 502, unit id 1"]
    CLI["Script CLI d'audit<br/>cli/modbus_audit.py (à venir)"] -. "requêtes sans authentification" .-> PLC
```

L'IHM et le script parlent le même protocole : l'automate ne peut pas distinguer un opérateur légitime d'un intrus.

## Structure du projet

```
plc/server.py                  automate simulé : serveur Modbus + cycle de scan + modèle du poste
nodered/flows.json             IHM Node-RED (Dashboard 2.0) à importer
docs/cartographie-memoire.md   carte mémoire de l'automate (CO, DI, HR, IR)
table-adresses.csv             la même carte, en tableau
tests/test_plc.py              tests de la logique de l'automate (pytest)
pyproject.toml / uv.lock       Python 3.13, pymodbus 3.15, ruff et pytest en dépendances de dev
```

## Installation

```
uv sync                                   # crée .venv et installe les versions verrouillées
cd ~/.node-red                            # Windows : cd $env:USERPROFILE\.node-red
npm install node-red-contrib-modbus @flowfuse/node-red-dashboard
```

## Lancement

```
uv run plc/server.py                      # l'automate (port 502 ; --port 5020 sous Linux/macOS)
node-red                                  # dans un autre terminal
```

Dans Node-RED (http://127.0.0.1:1880) : menu, Importer, `nodered/flows.json`, puis Déployer.
La page de supervision est http://127.0.0.1:1880/dashboard/regulation.

## Ce que fait l'automate

- **Procédé** : la charge du quartier suit une courbe horaire (creux à 4 h, pointe à 19 h) avec une
  inertie de quelques secondes. La tension vaut 20 kV x (1 + 1,25 % x (prise - 9)) - 1 V par ampère.
  Le temps est accéléré : 1 s réelle = 6 minutes, une journée dure 4 minutes.
- **Régulation** : en mode automatique, si la tension reste 5 s hors de la bande (consigne ± bande morte),
  l'automate monte ou descend la prise d'un cran. En mode manuel, les commandes Prise + et Prise -
  agissent directement.
- **Sécurité interne** : une consigne hors plage (consigne hors de 19 à 22 kV, bande hors de 0,7 à 5 %)
  est refusée. L'automate garde l'ancienne valeur, la réécrit et allume l'alarme DI 3 pendant 5 s.

Carte mémoire complète : [docs/cartographie-memoire.md](docs/cartographie-memoire.md).

## Tests et qualité

```
uv run pytest
uv run ruff format .
uv run ruff check .
```

## Cadre éthique et légal

Accéder ou se maintenir sans autorisation dans un système informatique, ou en fausser le fonctionnement,
est un délit en France (articles 323-1 à 323-3 du Code pénal), y compris sur le réseau de l'université.
Les essais d'attaque de ce projet ne visent que l'automate simulé, sur le poste local ou sur le réseau
isolé de la salle de TP.

## Script d'audit Modbus

Le script `cli/modbus_audit.py` joue le rôle d'un poste non autorisé sur le réseau. Il n'a ni mot de passe
ni documentation : seulement un client Modbus, comme l'IHM.

```
uv run cli/modbus_audit.py identify                 # sonde les adresses qui répondent dans chaque bloc
uv run cli/modbus_audit.py read --watch             # lit toutes les variables chaque seconde
uv run cli/modbus_audit.py write coil 0 0           # arrête le régleur
uv run cli/modbus_audit.py write register 0 22000   # change la consigne
uv run cli/modbus_audit.py report                   # résumé Markdown dans docs/rapport-audit.md
```

Garde-fous intégrés au script :

- **Liste blanche** : seule la cible 127.0.0.1 est acceptée ; toute autre adresse doit être ajoutée avec `--allow`.
- **Confirmation** : chaque écriture demande « oui » avant d'être envoyée (`--yes` pour une démonstration).
- **Journal** : chaque action est horodatée dans `logs/audit.log`.

## Scénarios d'attaque

Six scénarios ont été joués sur l'automate pendant que l'IHM supervisait le poste.
Le compte rendu complet, avec les mesures et les captures, est dans
[docs/analyse-risques.md](docs/analyse-risques.md).

| Scénario | Commande | Ce qu'on observe |
|---|---|---|
| Reconnaissance | `identify` | La carte mémoire se retrouve sans documentation |
| Espionnage | `read` | Tension, prise et charge sont lues sans mot de passe |
| Arrêt du régleur | `write coil 0 0` | Plus de régulation, sans alarme immédiate |
| Prises forcées | `write coil 1 0` puis `write coil 3 1` | La tension perd 1,2 kV en 2 s |
| Consigne de 22 kV | `write register 0 22000` | Appliquée : le quartier est alimenté à 21,6 kV |
| Consigne de 30 kV | `write register 0 30000` | Refusée par l'automate, alarme DI 3 |

Deux points ressortent :

- **Une consigne hors plage est bloquée, une consigne plausible ne l'est pas.** À 30 kV, l'automate refuse
  la valeur et seul le voyant « Consigne refusée » s'allume. À 22 kV, la consigne est appliquée et l'IHM
  l'affiche comme si un opérateur l'avait réglée : rien ne permet de voir qu'elle vient d'un intrus.
- **La tension mesurée est lisible par tous, mais pas modifiable.** Modbus n'a aucune fonction d'écriture
  pour les registres d'entrée (IR). L'intrus peut seulement changer la tension réelle en agissant sur le
  procédé. Un attaquant placé entre l'IHM et l'automate pourrait en revanche fausser l'affichage.

Ces scénarios sont rejoués automatiquement par `uv run pytest` (fichier `tests/test_attaques.py`).

## Contre-mesures

Déjà en place dans le projet :

- l'automate refuse les consignes hors plage et allume une alarme ;
- les mesures et les alarmes sont en lecture seule (IR et DI) ;
- le script d'audit ne vise que les adresses autorisées.

À mettre en place sur un vrai réseau : segmentation en zones (IEC 62443), pare-feu qui filtre les
écritures Modbus, liste blanche des clients autorisés, Modbus/TCP Security (TLS, port 802) et détection
des commandes que l'IHM n'a pas envoyées.

## Problèmes encore ouverts

Le bornage des consignes ne bloque que les valeurs absurdes. Les attaques suivantes fonctionnent
toujours sur l'automate actuel : rien dans le projet ne les empêche.

| Ce que l'intrus fait | Commande | Effet | Pourquoi rien ne l'arrête |
|---|---|---|---|
| Passe en manuel puis force les prises | `write coil 1 0` puis `write coil 3 1` | La tension perd 1,2 kV en 2 s (testé) | Les coils sont écrivables par tout le monde et l'automate obéit sans vérifier qui commande |
| Arrête le régleur | `write coil 0 0` | Plus de régulation ; aucune alarme tant que la charge ne bouge pas | L'arrêt est une commande normale ; seul le texte « Régleur : ARRÊTÉ » change sur l'IHM |
| Impose une consigne plausible | `write register 0 22000` ou `19000` | Le quartier est alimenté à 21,6 kV (testé) ou vers 19 kV | La valeur est dans la plage autorisée ; l'IHM l'affiche comme un réglage d'opérateur |
| Élargit la bande morte au maximum | `write register 1 500` | La tension peut dériver de 19 475 à 21 525 V sans réaction | 5 % est une valeur autorisée |
| Lit tout le procédé | `read --watch` | Tension, charge, prise et consignes connues en continu | Modbus n'a pas d'authentification |
| Réécrit en boucle une commande | `write coil 1 0` répété | L'opérateur repasse en AUTO, l'intrus annule aussitôt (non testé) | L'automate prend la dernière écriture reçue, d'où qu'elle vienne |
| Fausse l'écran de l'opérateur | homme du milieu entre l'IHM et l'automate | L'IHM affiche une fausse tension (non testé) | Modbus circule en clair, sans signature |

Deux défauts de robustesse ont aussi été relevés pendant les essais :

- deux ordres « Prise » envoyés dans le même cycle de 200 ms ne font qu'un seul cran ;
- les coils et les entrées discrètes répondent sur les adresses 0 à 15, alors que seules 0 à 3 servent.

Pistes pour les corriger : n'accepter les écritures que depuis l'adresse de l'IHM, filtrer les codes
fonction d'écriture au pare-feu, réduire la plage des consignes, demander une confirmation (ou deux
opérateurs) pour passer en manuel, et faire lever une alarme par l'IHM quand une commande change alors
qu'elle n'a rien envoyé.
