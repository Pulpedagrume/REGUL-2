# Régulation de la tension

## Contexte et but du projet

Ce projet simule la régulation de tension d'un poste HTB/HTA : un automate Modbus TCP règle la prise d'un transformateur, et une IHM Node-RED supervise le poste. Le but n'est pas la régulation en elle-même. Elle sert de support pour **montrer comment Modbus est utilisé dans l'industrie et pourquoi il n'est pas fiable face à une attaque** : le protocole n'a ni authentification, ni chiffrement, ni contrôle d'origine, donc l'automate exécute les ordres de n'importe quel poste du réseau, y compris ceux d'un intrus. Un script d'audit joue cet intrus (uniquement contre l'automate simulé local) et les attaques sont mesurées, puis rejouées par des tests automatiques.

**Où lire quoi** : le modèle de simulation est expliqué juste en dessous, l'utilisation de l'IA dans [Utilisation de l'IA](#utilisation-de-lia), les attentes de départ dans [Description prospective](#description-prospective-du-projet), les essais dans [Scénarios d'attaque](#scénarios-dattaque), et le bilan dans [Conclusion](#conclusion). Les détails sont dans [docs/](docs/) (voir le [tableau des documents](#structure-du-projet-et-documents)).

### Pourquoi réguler la tension ?

La tension livrée aux consommateurs doit rester proche de sa valeur nominale (20 kV). Trop basse, les moteurs chauffent et les appareils s'arrêtent ; trop haute, le matériel s'abîme. Or elle baisse naturellement quand la charge augmente. Les consommateurs demandent plus de puissance (P = U × I) et, la tension étant à peu près imposée, c'est le courant I qui augmente. Ce courant traverse la résistance R du réseau, qui est fixe, et y provoque une chute de tension R × I. La tension qui reste pour les consommateurs, U_source − R × I, est donc d'autant plus basse que le courant est élevé (le soir, en hiver avec le chauffage) : à prise fixe, elle perd environ 1 kV entre une nuit d'été et un soir d'hiver. On régule donc en changeant la prise du transformateur (environ 0,25 kV par prise) : on la monte quand la tension est trop basse, on la descend quand elle est trop haute.

## Modèle de simulation de la tension
La tension de sortie U_HTA ne dépend pas directement du jour :
Elle découle d'une chaîne de calcul. L'heure fait varier la charge et la tension du réseau (courbe type de la journée P(h), avec un creux la nuit et une pointe le soir).
Le jour fait varier la charge selon la saison S(jour).
Cette variation est représentée par un facteur allant de 0 à 1 : plus ce facteur est élevé, plus il y a de charge sur le réseau. Par exemple, en hiver, le facteur est maximal (1) : le chauffage électrique fait monter la consommation, la charge est élevée et la tension baisse davantage. En été, le facteur est plus faible (0,6) : la charge est environ 40 % plus basse et la chute de tension est moins marquée.

. La prise du régleur ajuste le rapport de transformation (1,25 % par prise, 0,25 kV environ).

Le modèle complet ajoute deux petits aléas lents, qui rendent chaque journée différente :

$$
\begin{aligned}
I_{\text{charge}} = 950 \times P(h) \times S(\text{jour}) \quad \text{(en A)}   \\
\\
U_{HTB} = 64 - 2 \times P(h) \quad \text{(en kV)}       \\
\\
U_{HTA} = 20 \times \frac{U_{HTB}}{63} \times \left(1 + 0{,}0125 \times (\text{prise} - 9)\right) - 0{,}001 \times I_{\text{charge}}    \text{   (en kV)}
\end{aligned}
$$

Pour démarrer, : plus d'aléas, saison figée en hiver (S = 1), tension amont fixée à 63 kV, et courbe de journée réduite à 4 points (4 h : 0,45 ; 9 h : 0,85 ; 19 h : 1,00). Il ne reste que l'heure et la prise comme variables, et l'écart avec le modèle complet reste inférieur à une prise (de −0,12 à +0,32 kV sur la journée). Cette version garde l'essentiel : la tension baisse quand la charge monte, et il faut remonter la prise pour compenser.

$$
\begin{aligned}
I_{\text{charge}} = 950 \times P_4(h) \quad \text{(en A)}\\
U_{HTA} = 20 \times \left(1 + 0{,}0125 \times (\text{prise} - 9)\right) - 0{,}001 \times I_{\text{charge}} \quad \text{(en kV)}
\end{aligned}
$$

### Comment j'ai conçu le modèle physique

Je suis parti de la grandeur à réguler : la tension de sortie du poste, nominale à 20 kV. Elle dépend de trois choses seulement : la tension reçue du réseau amont (HTB), le rapport de transformation fixé par la prise, et la chute de tension due au courant de charge. J'ai donc écrit une seule équation, U_HTA = 20 kV × (1 + 1,25 % × (prise − 9)) − 1 V par ampère. La prise 9 est la prise neutre et il y a 17 prises, ce qui donne environ ±2 kV de plage de réglage. Le coefficient de 1 V par ampère fixe l'ordre de grandeur : avec une pointe de 950 A, la tension perd environ 1 kV par rapport à la nuit, soit quatre prises à rattraper. C'est assez pour que la régulation ait un vrai travail à faire sans saturer la plage.

![Charge du poste selon le jour et l'heure : creux de nuit, pointe du soir à 950 A, saison figée en hiver dans le modèle retenu](docs/captures/modele_charge_jour_heure.png)

La carte ci-dessus représente mon modèle initial, plus complet : la charge du poste dépend de l'heure et du jour de l'année (courant = 950 A × profil horaire × facteur de saison). Je me suis ensuite rabattu sur un modèle plus simple, celui qui est réellement implémenté dans l'automate : la saison est figée en hiver (facteur 1) et seul le profil horaire fait varier la charge. Cela correspond à la ligne de janvier de la carte.

![Modèle réellement implémenté : charge de 428 A à 950 A sur la journée, et tension à prise fixe qui reste sous le seuil bas sans régulation](docs/captures/modele_implemente.png)

Ce graphique montre ce qui est en place dans l'automate : la charge suit le profil horaire (creux de 428 A à 4 h, pointe de 950 A à 19 h), et à prise neutre la tension reste toujours sous le seuil bas (de 19 572 V à 19 050 V). C'est pourquoi la régulation doit monter la prise.

La charge est la perturbation. Je l'ai modélisée par une courbe horaire (creux la nuit, pointe le soir) multipliée par un facteur de saison, puis j'ai gardé la version la plus simple qui conserve le comportement utile : saison figée en hiver, tension amont fixe, courbe réduite à quelques points et seulement l'heure et la prise comme variables. L'écart avec le modèle complet reste sous une prise. La charge suit sa courbe avec une inertie de quelques secondes et le temps est accéléré (1 s réelle = 6 minutes) pour qu'une journée tienne en 4 minutes et que les essais soient observables. L'automate lit la tension toutes les 200 ms (cycle de scan) et ne bouge la prise qu'après 5 s hors bande, comme un vrai régleur en charge, qui évite de faire usure et pompage.

## Utilisation de l'IA

J'ai utilisé un assistant IA, **Claude Sonnet 5.5 (effort « medium »)**, dans Claude Code. Voici ce qu'il a fait :

Avant de solliciter Claude Code, je passe par Gemini pour mettre à plat le contexte et formuler des consignes précises. Cet alignement en amont évite les approximations et rend l'exécution beaucoup plus fiable.

| Partie | Ce que Claude a fait |
|---|---|
| Automate (`plc/server.py`) | La partie technique : serveur Modbus avec `pymodbus`, `asyncio` et cycle de scan. |
| Modèle de simulation de la tension | J'ai défini moi-même les variables qui font varier la tension de sortie et la charge (heure, saison, prise, courant). L'IA m'a ensuite aidé à dimensionner correctement les formules (coefficients, ordres de grandeur) pour obtenir un modèle réaliste. |
| IHM Node-RED | Aide pour la configuration des nœuds Modbus et corrections. |
| Script d'audit (`cli/modbus_audit.py`) | Écrit à partir de ma demande. |
| Tests (`tests/`) | Écrits à partir de ma demande. |
| Documents (analyse de risques, cartographie mémoire, rapport d'audit) | Rédaction et mise en forme. |

Plutôt que d'exploser ma fenêtre de contexte et de perdre en précision sur des conversations à rallonge, je demande à l'agent de me générer un fichier de passation (fait, décisions, reste à faire, fichiers touchés) et je repars sur une conversation vierge avec. Ça économise des tokens et garde le contexte propre.

### Outil et modèle

- **Modèle** : Claude Sonnet 5.5 (identifiant `claude-sonnet-5-5`), réglé sur l'effort « medium ».
- **Outil** : Claude Code, l'extension de VS Code. Il lit les fichiers du dossier, lance des commandes (`uv`, `git`, `npm`)
  et modifie le code directement. Il n'a pas de mémoire entre deux sessions : il relit le README et le code à chaque fois.
- **Au début du projet**, j'ai aussi utilisé Claude en version cloud (en ligne), avant de passer à Claude Code.
- **Données envoyées** : le code et les documents du projet. Le projet ne contient aucun secret et la cible des essais est
  l'automate simulé local (127.0.0.1).

### Contraintes liées aux modèles d'IA

Sur la partie audit et tests d'intrusion (`cli/modbus_audit.py` et scénarios d'attaque), les modèles récents ont bloqué plusieurs demandes par mesure de sécurité, même en précisant que la cible était un automate simulé en local (127.0.0.1). J'ai dû basculer sur un modèle plus ancien et moins restrictif pour générer le client d'audit, tout en limitant strictement les essais à mon environnement local isolé.

### Méthode de travail

1. **Cadre.** J'ai entièrement conçu le système avant d'ouvrir l'IA : le modèle physique de régulation HTB/HTA, l'architecture globale (automate, IHM, script d'audit en Modbus TCP), la cartographie mémoire et le périmètre des tests.
2. **Demander par petites étapes.** Une demande = une tâche précise (« lance l'automate », « sépare le projet en
   parties »), jamais « fais tout le projet ».
3. **Donner le contexte.** Claude lit le README et le code du dépôt ; je précise la contrainte quand elle compte (par
   exemple : « ce qui est simple, je le fais ; ce qui est trop technique, c'est Claude »).
4. **Vérifier ce qu'il produit.** Je lance l'automate, je regarde l'IHM, j'exécute `uv run pytest` et j'observe les
   attaques moi-même avant de garder un résultat. Un résultat n'est pas écrit dans l'analyse tant qu'il n'a pas été vu.
5. **Corriger quand c'est faux.** Claude se trompe : par exemple, en modifiant ce README, il a supprimé par erreur le titre
   d'une section ; je l'ai vu en relisant, et il l'a rétabli. Les erreurs de ce genre sont la raison de la relecture.

## Description prospective du projet

Ce que le projet devait être, écrit avant les essais. Les résultats sont dans la section « Scénarios d'attaque ».

### Objectif

Représenter un système industriel simple et crédible, puis montrer sa fragilité face aux attaques sur Modbus TCP :
envoyer de fausses informations par la console, analyser leurs conséquences et chercher des solutions.

### Attentes sur le système simulé

- **Un procédé lisible** : la tension est la grandeur réglée, la charge du quartier est la perturbation, la prise du
  transformateur est l'actionneur. La boucle est fermée : quand la charge monte, la tension baisse, et il faut monter la prise.
- **Un automate proche d'un vrai** : cycle de scan, mémoire Modbus à quatre blocs (CO, DI, HR, IR) et au moins une
  sécurité interne.
- **Le modèle le plus simple qui garde l'essentiel** : pas de saison ni d'aléas, seulement l'heure et la prise.
- **Un seul canal entre les briques** : tout passe par Modbus TCP.

### Attentes sur l'IHM

Voir d'un coup d'œil la tension, la charge, la prise et les alarmes ; commander la marche, le mode, les prises, la
consigne et la bande morte ; voir qu'on a perdu la communication avec l'automate.

### Attentes sur la partie cybersécurité

Un script en ligne de commande se comporte comme un poste inconnu du réseau : sans mot de passe, et uniquement contre
l'automate simulé du poste local. Quatre hypothèses sont posées avant les essais :

| | Hypothèse | Vérifiée par |
|---|---|---|
| H1 | L'automate exécute toute écriture bien formée, sans distinguer l'IHM d'un intrus | Scénarios 3, 4 et 5 |
| H2 | Le bornage des consignes arrête une valeur absurde, mais pas une valeur plausible | Scénarios 5 et 6 |
| H3 | La mesure de tension ne peut pas être écrite par le réseau (registre d'entrée), mais pourrait être trompée à l'écran | Test `test_mesures_non_falsifiables` : écrire à l'adresse 0 modifie la consigne (HR 0), pas la mesure (IR 0) ; la partie « écran » n'est pas testée |
| H4 | L'attaque la plus discrète, l'arrêt du régleur, ne déclenche aucune alarme immédiate | Scénario 3 |

Livrables attendus : des scénarios mesurés, des tests automatiques qui les rejouent, et des contre-mesures.

### Hors périmètre

Le réalisme d'un vrai poste source (protections, automatismes de réseau), le matériel réel et les outils d'attaque
généraux : le script ne vise que l'automate simulé.

### Contraintes

Python 3.13 géré par uv, pymodbus 3.15, Node-RED 5 avec Dashboard 2.0, un code lisible, et les livrables du guide du
projet.

## Architecture

```mermaid
flowchart LR
    IHM["IHM Node-RED<br/>http://127.0.0.1:1880/dashboard/regulation"] -- "Modbus TCP : lecture / écriture" --> PLC["Automate simulé<br/>plc/server.py<br/>port 502, unit id 1"]
    CLI["Script CLI d'audit<br/>cli/modbus_audit.py"] -. "requêtes sans authentification" .-> PLC
```

L'IHM et le script parlent le même protocole : l'automate ne peut pas distinguer un opérateur légitime d'un intrus.

## Structure du projet et documents

Le README est le point d'entrée : tous les autres documents sont listés ici, chacun avec un rôle unique.

| Document | Rôle | À ouvrir pour |
|---|---|---|
| [docs/cartographie-memoire.md](docs/cartographie-memoire.md) | Carte mémoire de l'automate (adresse, symbole, type, unité, accès) | Écrire un client ou modifier l'IHM |
| [docs/analyse-risques.md](docs/analyse-risques.md) | Essais d'attaque, failles de Modbus en détail, contre-mesures | Évaluer les risques |
| [docs/rapport-audit.md](docs/rapport-audit.md) | Rapport produit par la commande `report` à partir du journal | Voir un exemple de sortie du script |
| [docs/captures/](docs/captures/) | Captures de l'IHM pendant les essais | Voir l'effet des attaques |

Le code et la configuration :

```
plc/server.py                  automate simulé : serveur Modbus + cycle de scan + modèle du poste
cli/modbus_audit.py            script d'audit : identify, read, write, report
nodered/flows.json             IHM Node-RED (Dashboard 2.0) à importer
tests/test_plc.py              tests de la logique de l'automate
tests/test_attaques.py         tests qui rejouent les scénarios d'attaque
pyproject.toml / uv.lock       Python 3.13, pymodbus 3.15, ruff et pytest en dépendances de dev
requirements.txt               copie minimale des dépendances (pyproject.toml fait foi)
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

L'automate n'écoute qu'en local (127.0.0.1). Si vous le lancez sur le port 5020, passez aussi `--port 5020` au script d'audit (port 502 par défaut) et dans le nœud de connexion Node-RED.

Dans Node-RED (http://127.0.0.1:1880) : menu, Importer, `nodered/flows.json`, puis Déployer.
La page de supervision est http://127.0.0.1:1880/dashboard/regulation.

## Ce que fait l'automate

- **Procédé** : la charge du quartier suit une courbe horaire (creux à 4 h, pointe à 19 h) avec une
  inertie de quelques secondes. La tension vaut 20 kV × (1 + 1,25 % × (prise − 9)) − 1 V par ampère.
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

## Cybersécurité : les failles de Modbus TCP

Modbus date de 1979. Il a été conçu pour relier un automate à quelques équipements sur une liaison série, dans un
atelier fermé où l'on supposait que tout appareil branché était digne de confiance. Modbus TCP reprend ce principe sur
un réseau Ethernet, port 502. La sécurité n'a jamais fait partie du protocole : ce sont des **absences**, pas des bogues.

| Faille | Ce que cela veut dire | Où on la voit dans le projet |
|---|---|---|
| **Pas d'authentification** | Le serveur ne demande pas qui parle. L'*unit id* est une adresse, pas un identifiant secret. | Le script d'audit agit comme l'IHM, sans mot de passe (scénarios 2 à 5). |
| **Pas d'autorisation** | Tout client peut utiliser tous les codes fonction. Il n'existe pas de rôle « lecture seule » dans le protocole. | L'intrus écrit CO et HR comme un opérateur. |
| **Pas de chiffrement** | Les trames circulent en clair : adresse, valeur et code fonction se lisent à l'œil. | L'écriture de 22 000 V dans HR 0 donne `06 00 00 55 F0` (voir [l'analyse de risques](docs/analyse-risques.md), section 9). |
| **Pas d'intégrité ni de signature** | Rien ne prouve que la réponse vient de l'automate ni qu'elle n'a pas été modifiée en route. | Un homme du milieu pourrait fausser l'écran de l'opérateur (non testé). |
| **Pas de mémoire des actes** | L'automate prend la dernière écriture reçue et ne garde pas la trace de qui l'a envoyée. | Une consigne plausible apparaît comme un réglage d'opérateur (scénario 5). |
| **Cartographie découvrable** | Une adresse inexistante répond par une exception, donc on retrouve la carte mémoire en sondant. | La commande `identify` reconstruit la carte sans documentation (scénario 1). |

Le tableau se lit avec la triade **confidentialité, intégrité, disponibilité** :

- **Confidentialité** : tout est lisible par tout le monde (scénarios 1 et 2). La charge d'un quartier renseigne sur
  l'activité de ses habitants.
- **Intégrité** : les ordres et les consignes sont acceptés sans contrôle d'origine (scénarios 4 et 5). Seul le bornage
  des valeurs, côté automate, limite les dégâts.
- **Disponibilité** : arrêter le régleur supprime la régulation sans alarme immédiate (scénario 3). Dans l'industrie,
  c'est souvent la disponibilité et la sûreté qui comptent le plus.

Ce que le projet ne montre pas : l'automate simulé tourne sur le poste local, sans pare-feu ni équipement réseau, et
je n'ai pas testé d'interception du trafic ni de saturation. Un équipement réel peut se comporter autrement
(connexions limitées, codes fonction de diagnostic, mauvaise gestion d'une trame mal formée). Les parades sont dans la
section « Contre-mesures » ; la version détaillée de cette partie est dans [docs/analyse-risques.md](docs/analyse-risques.md).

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

L'IHM en fonctionnement normal, puis pendant trois des scénarios (captures d'un rejeu du 01/12/2026) :

![IHM en fonctionnement normal : tension dans les seuils, régulation automatique](docs/captures/0_fonctionnement_normal.png)

![Prises forcées : six ordres « Prise - » en mode manuel, la tension passe sous le seuil bas](docs/captures/4_prises_forcees.png)

![Consigne de 22 kV : la prise monte à 17 et la tension dépasse 21,5 kV](docs/captures/5_consigne_22kV.png)

![Consigne de 30 kV : refusée par l'automate, seul le voyant « Consigne refusée » s'allume](docs/captures/6_consigne_30kV_refusee.png)

Une vidéo de démonstration des attaques est disponible : [docs/demo_attaque.mp4](docs/demo_attaque.mp4) (cliquer pour la lire dans GitHub).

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

## Conclusion

### Résultats espérés

Avant les essais, j'attendais quatre choses (hypothèses H1 à H4 plus haut) : que l'automate exécute toute écriture bien formée sans distinguer l'IHM d'un intrus, que le bornage des consignes arrête une valeur absurde mais pas une valeur plausible, que la mesure de tension ne puisse pas être écrite par le réseau, et que l'arrêt du régleur ne déclenche aucune alarme immédiate.

### Résultats obtenus

- **H1 confirmée.** Le script d'audit, sans mot de passe, arrête le régleur, passe l'automate en manuel et force les prises : la tension perd 1,2 kV en 2 s. L'automate obéit comme il obéit à l'IHM.
- **H2 confirmée.** Une consigne de 30 kV est refusée (alarme DI 3), mais une consigne de 22 kV est appliquée et le quartier est alimenté à 21,6 kV. L'IHM l'affiche comme un réglage d'opérateur.
- **H3 confirmée en partie.** La tension mesurée est en lecture seule (test automatique). L'idée qu'un homme du milieu fausse l'écran de l'opérateur n'a pas été testée.
- **H4 confirmée.** L'arrêt du régleur ne lève aucune alarme tant que la charge ne bouge pas : seul le texte « Régleur : ARRÊTÉ » change.

Le projet montre donc que les seules protections réellement efficaces sont celles que l'automate implémente lui-même (le bornage), et qu'elles ne couvrent pas les valeurs plausibles. Il reste des attaques ouvertes (voir « Problèmes encore ouverts ») et des limites : tout tourne en local, sans pare-feu, et je n'ai testé ni interception du trafic ni saturation.

### Ce que j'ai appris

- **Modbus** : la structure en quatre blocs (CO, DI, HR, IR), les codes fonction, l'adressage base 0 et la façon dont une adresse inexistante trahit la carte mémoire. J'ai compris concrètement que ses failles sont des absences de fonctions de sécurité, pas des bogues.
- **Modélisation d'un procédé** : partir d'une équation physique simple (chute de tension R × I, rapport de transformation), la simplifier jusqu'à ce qu'il ne reste que l'heure et la prise, et vérifier que l'écart avec le modèle complet reste acceptable.
- **Cybersécurité industrielle** : raisonner avec la triade confidentialité, intégrité, disponibilité, formuler des hypothèses avant d'attaquer, puis les confirmer ou non par la mesure.
- **Méthode** : découper le travail en petites étapes avec l'IA, tout vérifier moi-même (lancer l'automate, observer l'IHM, exécuter les tests) et reconnaître ce que j'ai laissé faire à l'IA.
