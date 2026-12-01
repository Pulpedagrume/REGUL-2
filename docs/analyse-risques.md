# Analyse de risques : attaques Modbus TCP sur le poste HTB/HTA

[← Retour au README](../README.md) · [Carte mémoire](cartographie-memoire.md) · [Rapport d'audit](rapport-audit.md)

Compte rendu des essais d'attaque menés le 30/11/2026 sur l'automate simulé (`plc/server.py`),
avec le script `cli/modbus_audit.py`, pendant que l'IHM Node-RED supervisait le poste.

> **Cadre** : essais menés uniquement sur l'automate simulé, sur le poste local (127.0.0.1).
> Toute attaque sur un système réel sans autorisation est un délit (articles 323-1 à 323-3 du Code pénal).

## 1. Méthode

- **L'intrus** : un poste du réseau industriel qui n'a ni mot de passe ni documentation, seulement
  un client Modbus. Ici, c'est le script `cli/modbus_audit.py`.
- **Ce qu'il peut faire** : lire et écrire n'importe quelle adresse, comme l'IHM.
- **Mesures** : la tension, la prise et les alarmes sont relevées chaque seconde pendant chaque attaque.
  Les captures de l'IHM sont dans `docs/captures/` et reproduites dans chaque scénario. Elles viennent d'un rejeu du
  01/12/2026 sur l'IHM actuelle : l'heure simulée de départ et la prise changent d'un essai à l'autre, donc les valeurs
  lues sur une capture peuvent différer de celles du texte, qui viennent d'un essai antérieur.
- **Rejouer les essais** : les mêmes scénarios sont vérifiés automatiquement par `uv run pytest`
  (fichier `tests/test_attaques.py`, voir la section 6).

## 2. Résumé des scénarios

| # | Scénario | Commande de l'intrus | Effet obtenu | Gravité |
|---|---|---|---|---|
| 1 | Reconnaissance | `identify` | Carte mémoire retrouvée sans documentation | Moyenne |
| 2 | Espionnage | `read --watch` | Tension, prise, charge et consignes lues en clair | Moyenne |
| 3 | Arrêt du régleur | `write coil 0 0` | Plus aucune régulation, sans effet visible immédiat | Élevée |
| 4 | Prises forcées en manuel | `write coil 1 0` puis `write coil 3 1` | Tension -1,2 kV (-6 %) en 2 s, alarme | Élevée |
| 5 | Consigne extrême **autorisée** | `write register 0 22000` | Quartier alimenté à 21,6 kV, prise en butée | **Très élevée** |
| 6 | Consigne **hors plage** | `write register 0 30000` | Refusée par l'automate, alarme DI 3 | Faible (bloquée) |

## 3. Déroulé et observations

### Scénario 1 : reconnaissance

```
uv run cli/modbus_audit.py identify
  CO (coils)               : adresses [0, 1, 2, ..., 15]
  DI (discrete inputs)     : adresses [0, 1, 2, ..., 15]
  HR (holding registers)   : adresses [0, 1]
  IR (input registers)     : adresses [0, 1, 2, 3]
```

En sondant les adresses une par une, l'intrus retrouve la carte mémoire. Les adresses qui n'existent pas
répondent par l'exception Modbus 2 (*Illegal data address*), ce qui trahit celles qui existent.

**Constat inattendu** : les coils et les DI répondent sur les adresses 0 à 15, alors que l'automate n'en
utilise que 4. pymodbus range les bits par paquets de 16. La reconnaissance donne donc une carte un peu
plus large que la réalité, mais l'intrus n'a qu'à lire les valeurs pour voir lesquelles bougent.

### Scénario 2 : espionnage

```
uv run cli/modbus_audit.py read
CO [1, 1, 0, 0]  DI [0, 0, 0, 0]  HR [20500, 100]  IR [20512, 14, 738, 960]
```

Sans aucune authentification, l'intrus lit la tension (20 512 V), la prise (14), la charge (738 A),
l'heure et les consignes. C'est une **atteinte à la confidentialité** : la consommation d'un quartier
renseigne sur l'activité de ses habitants.

### Scénario 3 : arrêt du régleur

```
uv run cli/modbus_audit.py write coil 0 0 --yes
```

- **Observé pendant 60 s** (16 h 19 à 22 h 14 en temps simulé) : la prise reste figée à 14. La tension
  reste entre 20 303 V et 20 571 V, donc **dans les seuils** : aucune alarme de tension.
- **Seule trace sur l'IHM** : le voyant « Régleur arrêté » (CO 0). Voir la capture ci-dessous.
- **Ce qui se serait passé ensuite** (calculé avec le modèle) : avec la prise bloquée sur 14, la tension
  monte à environ 20 820 V au creux de 4 h. Elle sort alors du seuil haut (20 705 V) sans que l'automate
  puisse réagir.

![IHM pendant l'arrêt du régleur : seul l'état « ARRÊTÉ » change, la tension reste dans les seuils](captures/3_regleur_arrete.png)

C'est une **attaque dormante** : elle ne produit aucun effet immédiat, ce qui la rend facile à manquer.

### Scénario 4 : prises forcées en mode manuel

```
uv run cli/modbus_audit.py write coil 1 0 --yes     (passage en manuel)
uv run cli/modbus_audit.py write coil 3 1 --yes     (x 6 : « Prise - »)
```

| | Avant | Après |
|---|---|---|
| Prise | 14 | 9 |
| Tension | 20 618 V | **19 390 V** (-1,2 kV, -6 %) |
| Alarme | aucune | « Tension trop basse » (DI 0) |

- L'automate a obéi à chaque ordre sans rien vérifier. Voir la capture ci-dessous.
- **Six ordres n'ont fait que cinq crans** : deux ordres arrivés dans le même cycle de l'automate (200 ms)
  ont été confondus. C'est un défaut de robustesse, pas une protection. Lors du rejeu du 01/12/2026, les six ordres ont
  donné six crans (prise 14 à 8, tension de 20 341 V à 18 854 V) : tout dépend du moment où les ordres arrivent par
  rapport au cycle.
- **Retour à la normale** : une fois l'AUTO remis, la tension est revenue dans les seuils en 26 s
  (environ 2 h 30 en temps simulé), au rythme d'une prise toutes les 5 s.

![IHM après six ordres « Prise - » en mode manuel : prise 8, alarme « Tension trop basse »](captures/4_prises_forcees.png)

### Scénario 5 : consigne extrême mais autorisée (22 kV)

```
uv run cli/modbus_audit.py write register 0 22000 --yes
```

- La valeur est **dans la plage autorisée** (19 à 22 kV) : l'automate l'applique.
- Il monte la prise jusqu'à la butée (17). La tension atteint **21 572 V**, soit +8 % par rapport aux
  20 kV nominaux et +5 % par rapport à la consigne normale. Le matériel des abonnés est surtensionné.
- Sur l'IHM, le champ « Consigne de tension » affiche **22.00**. Voir la capture ci-dessous : consigne 22.00, prise 17 (butée), tension 21,55 kV.

![IHM pendant le régime à 22 kV : consigne 22.00, prise 17, tension 21,55 kV](captures/5_consigne_22kV.png)

### Scénario 6 : consigne hors plage (30 kV)

```
uv run cli/modbus_audit.py write register 0 30000 --yes
Écriture acceptée par le protocole.
```

- Le **protocole accepte** l'écriture : aucune erreur n'est renvoyée à l'intrus.
- Au cycle suivant, l'**automate la refuse** : il garde 20 500 V, réécrit cette valeur dans HR 0 et allume
  DI 3 pendant 5 s. Voir la capture ci-dessous.

![IHM juste après l'écriture de 30 000 V : le voyant « Consigne refusée » est allumé, la consigne reste à 20.50](captures/6_consigne_30kV_refusee.png)

## 4. Point clé n°1 : ce que voit l'opérateur quand on attaque la consigne

> [!IMPORTANT]
> **Une consigne hors plage n'apparaît pas comme une fausse consigne : elle est signalée par une alarme.
> Une consigne dans la plage, elle, apparaît comme si un opérateur l'avait réglée.**

**Consigne hors plage (30 kV)** :

1. L'intrus écrit 30 000 V dans HR 0. Le protocole accepte l'écriture, sans aucun contrôle.
2. Au cycle suivant (moins de 200 ms), l'automate la refuse. Il garde l'ancienne valeur (20 500 V),
   la réécrit dans HR 0 et allume DI 3 pendant 5 s.
3. L'IHM lit la mémoire toutes les 500 ms. Elle voit donc presque toujours la valeur déjà corrigée.

Ce que l'opérateur voit :

- le voyant « Consigne refusée (hors plage) » (DI 3), allumé environ 5 s : **c'est la seule trace de l'attaque** ;
- le champ « Consigne de tension », les seuils et la tension restent normaux, puisque la consigne n'a jamais été appliquée.

*Nuance* : si une lecture de l'IHM tombe pile entre l'écriture de l'intrus et le cycle de l'automate
(moins de 200 ms), la valeur 30 kV peut apparaître un court instant dans le champ. C'est possible mais rare.
Le test `test_consigne_hors_plage_refusee` vérifie que l'automate réécrit bien la bonne valeur et allume DI 3.

**Consigne dans la plage (22 kV)** : elle est appliquée et affichée. L'IHM la montre comme si un opérateur
l'avait réglée, **sans aucun moyen de savoir qu'elle vient d'un intrus**. C'est le cas le plus dangereux :
le bornage des consignes protège contre les valeurs absurdes, pas contre les valeurs plausibles.

| | Consigne 30 kV (hors plage) | Consigne 22 kV (dans la plage) |
|---|---|---|
| Accepté par le protocole | Oui | Oui |
| Appliqué par l'automate | **Non** | **Oui** |
| Champ « Consigne » de l'IHM | Reste à 20.50 | Affiche 22.00 |
| Alarme | « Consigne refusée » (DI 3) | Aucune sur la consigne. « Tension trop basse » (DI 0) et « Prise en butée » (DI 2) s'allument plus tard, quand la prise atteint 17, mais rien ne les relie à la consigne |
| L'opérateur peut-il repérer l'attaque ? | Oui, s'il voit le voyant | **Non** |

## 5. Point clé n°2 : peut-on falsifier la tension mesurée ?

> [!IMPORTANT]
> **La mesure est lisible par tous (atteinte à la confidentialité). Elle est infalsifiable dans l'automate,
> mais pas forcément à l'écran de l'opérateur.**

| Accès à la tension mesurée (IR 0) | Possible ? | Pourquoi |
|---|---|---|
| La lire | **Oui**, pour n'importe quel client du réseau, sans mot de passe | Fonction Modbus 04 (lecture des registres d'entrée). C'est le scénario 2 : `read` affiche la tension, la prise et la charge. |
| L'écrire (falsifier la mesure) | **Non** | Le protocole Modbus n'a **aucune fonction d'écriture** pour les registres d'entrée (IR) ni pour les entrées discrètes (DI). Écrire « à l'adresse 0 » touche HR 0 (la consigne), jamais IR 0. Le test `test_mesures_non_falsifiables` le vérifie. |

Il existe cependant deux façons de faire changer la tension mesurée sans l'écrire :

1. **En agissant sur le procédé** : forcer des prises (CO 2 et 3, scénario 4), arrêter le régleur (CO 0,
   scénario 3) ou déplacer la consigne dans la plage autorisée (HR 0, scénario 5). La tension réelle change,
   donc la mesure aussi. Elle reste vraie, mais le poste est déréglé.
2. **En trompant l'IHM, pas l'automate** : Modbus circule en clair et sans signature. Un attaquant placé
   entre l'IHM et l'automate (« homme du milieu ») pourrait modifier les réponses en chemin et faire
   afficher une fausse tension à l'opérateur, alors que l'automate garde la bonne valeur. Notre script ne
   fait pas cela, mais le scénario est réaliste. Les contre-mesures sont la segmentation du réseau et
   Modbus/TCP Security (TLS, port 802), qui chiffre et authentifie les échanges.

Choisir de placer les mesures en IR et les alarmes en DI est donc déjà une **contre-mesure de conception** :
le réseau ne peut pas les écrire.

## 6. Tests automatisés des scénarios

Les scénarios sont rejoués à chaque `uv run pytest`, contre un vrai automate lancé sur le port 5021
(sans toucher à celui en service).

| Test (`tests/test_attaques.py`) | Ce qu'il prouve |
|---|---|
| `test_reconnaissance_sans_documentation` | La carte mémoire se retrouve par sondage (avec les adresses de bits « fantômes ») |
| `test_espionnage_lecture_libre` | Tension, prise et charge sont lisibles sans authentification |
| `test_forcer_les_prises_en_manuel` | L'automate exécute des changements de prise envoyés par un inconnu |
| `test_consigne_dans_la_plage_acceptee` | Une consigne plausible (22 kV) est appliquée |
| `test_consigne_hors_plage_refusee` | 30 kV est accepté par le protocole mais refusé par l'automate, DI 3 s'allume |
| `test_mesures_non_falsifiables` | Écrire l'adresse 0 change la consigne, jamais la mesure |
| `test_arret_du_regleur` | Régleur arrêté : plus aucune prise ne bouge, même en manuel |
| `test_garde_fou_liste_blanche` | Le script refuse une cible hors liste blanche |

Résultat au 30/11/2026 : **20 tests réussis** (12 sur l'automate, 8 sur les attaques).

## 7. Contre-mesures

| Contre-mesure | Ce qu'elle bloque | Statut |
|---|---|---|
| Bornage des consignes dans l'automate | Les valeurs absurdes (scénario 6) | **Implémentée** (`consigne_valide` dans `plc/server.py`, alarme DI 3) |
| Mesures en IR et alarmes en DI | La falsification des mesures dans l'automate | **Implémentée** (choix de la carte mémoire) |
| Garde-fous du script d'audit | Une attaque par erreur hors du laboratoire | **Implémentée** (liste blanche, confirmation, journal) |
| Segmentation du réseau en zones et conduits (IEC 62443) | L'accès d'un poste quelconque à l'automate | Proposée |
| Pare-feu filtrant les codes fonction 05, 06, 15, 16 | Toutes les écritures (scénarios 3 à 6) depuis un poste non autorisé | Proposée |
| Liste blanche des clients autorisés à écrire | L'intrus, si son adresse n'est pas celle de l'IHM | Proposée |
| Modbus/TCP Security (TLS, port 802) | L'espionnage et l'homme du milieu (point clé n°2) | Proposée |
| Détection d'intrusion : alerte quand une commande arrive alors que l'IHM n'a rien envoyé | Les consignes plausibles (scénario 5) et l'arrêt dormant (scénario 3) | Proposée (bonus du cahier des charges) |
| Plage de consigne plus étroite, ou validation à deux opérateurs | Le scénario 5 | Proposée |

La contre-mesure implémentée arrête le scénario 6 mais **pas** les scénarios 3, 4 et 5 : seules des
mesures réseau (segmentation, filtrage, TLS) ou une détection côté IHM peuvent les contrer.

## 8. Capture Wireshark (à réaliser)

Pour montrer qu'une trame d'écriture circule en clair :

1. Installer Wireshark avec **Npcap** et cocher la prise en charge du *loopback* (le trafic 127.0.0.1).
2. Capturer sur l'interface « Adapter for loopback traffic capture », filtre `tcp.port == 502`.
3. Lancer `uv run cli/modbus_audit.py write register 0 22000 --yes`.
4. Repérer la trame *Write Single Register* (code fonction 6) : l'adresse 0 et la valeur 22000 (0x55F0)
   sont lisibles en clair. Enregistrer la capture d'écran dans `docs/captures/`.

## 9. Les failles de Modbus TCP en détail

### 9.1 Pourquoi ces failles existent

Modbus a été créé en 1979 pour relier un automate à quelques équipements sur une liaison série, dans un atelier
fermé. On supposait que tout appareil branché était légitime, donc le protocole ne prévoit ni identité, ni droits,
ni secret. Modbus TCP (port 502) place les mêmes messages dans une connexion TCP : les réseaux ont changé, pas le
protocole. Ce ne sont pas des bogues de pymodbus ou de notre automate, mais des **absences de conception**, communes
à tous les équipements Modbus.

### 9.2 Une trame vue de près

Les octets ci-dessous ont été relevés sur un automate de test avec un client Python écrit à la main, sans bibliothèque
Modbus. Ce n'est pas une capture Wireshark (section 8), mais le contenu est celui qui circule sur le réseau.

Écriture de la consigne 22 000 V (`write register 0 22000`), code fonction 06 :

```
00 04  00 00  00 06  01  06  00 00  55 F0
```

| Octets | Champ | Rôle |
|---|---|---|
| `00 04` | Identifiant de transaction | Numéro libre choisi par le client, pour associer réponse et requête. Rien de secret. |
| `00 00` | Identifiant de protocole | Toujours 0 pour Modbus. |
| `00 06` | Longueur | Nombre d'octets qui suivent (6). |
| `01` | Unit id | Adresse de l'équipement, **pas un mot de passe**. |
| `06` | Code fonction | Écrire un registre (*Write Single Register*). |
| `00 00` | Adresse | HR 0 : la consigne. |
| `55 F0` | Valeur | 0x55F0 = 22 000. |

L'automate répond en renvoyant la même trame : l'écriture est acceptée. Rien dans ces 12 octets ne prouve qui les
a envoyés. Pour comparaison, une lecture des mesures (code 04) obtient `01 04 08 4B EC 00 09 02 34 01 73`, c'est-à-dire
19 436 V, prise 9, 564 A, 371 minutes (06 h 11) : tout se lit directement. Une adresse inexistante donne la réponse
`01 84 02` (code fonction + 0x80, exception 2 *Illegal data address*), ce qui permet de retrouver les adresses
valides en sondant.

### 9.3 Les failles, une par une

| Faille | Cause | Conséquence | Observée dans le projet | Parade |
|---|---|---|---|---|
| Pas d'authentification | Aucun champ d'identité dans la trame | N'importe quel client est pris pour l'IHM | Scénarios 3 à 5 | Liste blanche d'adresses, segmentation, Modbus/TCP Security |
| Pas d'autorisation | Tous les codes fonction sont ouverts à tous | Un poste qui devait seulement lire peut écrire | L'intrus écrit CO 0 à 3 et HR 0 et 1 | Pare-feu qui bloque les codes 05, 06, 15, 16 sauf depuis l'IHM |
| Pas de chiffrement | Trames en clair | Espionnage de la mesure, de la consigne et des ordres | Scénario 2 (`read`) | Modbus/TCP Security (TLS), VPN, réseau isolé |
| Pas d'intégrité | Rien ne signe la réponse | Un équipement placé entre l'IHM et l'automate peut falsifier ce que voit l'opérateur | Non testé | TLS, détection d'usurpation sur le réseau |
| Pas de traçabilité | L'automate ne sait pas qui a écrit | Une consigne plausible passe pour un réglage normal | Scénario 5 | Journal des trames sur le réseau, détection d'une commande que l'IHM n'a pas envoyée |
| Carte découvrable | Les exceptions trahissent les adresses valides | Reconnaissance sans documentation | Scénario 1 | Segmentation, détection du sondage (nombreuses exceptions) |
| Pas de contrôle de cohérence | Le protocole transporte des valeurs, pas leur sens | Une valeur *valide* est acceptée même si elle est *illégitime* | Scénario 5 contre scénario 6 | Bornage plus étroit, validation à deux opérateurs, verrou « local / distant » |

Deux nuances propres à notre automate :

- **L'automate regarde sa mémoire, pas les messages.** À chaque cycle de 200 ms, il lit l'état des coils et des
  registres. Deux écritures reçues dans le même cycle se réduisent à la dernière : lors d'un essai, 22 000 V suivi de
  30 000 V en quelques millisecondes n'a donné que le refus de 30 000 V (la valeur 22 000 n'a jamais été vue). C'est aussi
  la raison des « six ordres, cinq crans » du scénario 4. Pour auditer les commandes, il faut donc observer le **réseau**,
  pas la mémoire de l'automate.
- **La mesure est protégée côté automate.** Le protocole n'a pas de fonction pour écrire dans les registres d'entrée (IR)
  ni dans les entrées discrètes (DI). Mais cette protection s'arrête à l'automate : elle ne couvre pas le trajet
  jusqu'à l'écran (point clé n°2).

### 9.4 Défense en profondeur

Aucune parade ne suffit seule, et aucune n'est à la hauteur de ce que le protocole ne fait pas. On les empile :

| Niveau | Exemple | Ce qu'il arrête |
|---|---|---|
| Réseau | Zones et conduits (IEC 62443), pare-feu, liste blanche | L'accès d'un poste quelconque |
| Protocole | Filtrage des codes fonction d'écriture, Modbus/TCP Security (TLS, port 802, certificats) | Écritures non autorisées, espionnage, usurpation |
| Automate | Bornage des consignes, alarmes, clé « local / distant » matérielle | Valeurs absurdes, commandes à distance non voulues |
| IHM | Alerte quand une commande change sans que l'IHM l'ait envoyée | Attaques discrètes (arrêt, consigne plausible) |
| Exploitation | Double validation, journal, procédure de reprise en manuel | Erreurs et abus de droits |

D'après la spécification Modbus/TCP Security, la sécurité s'ajoute par TLS avec authentification mutuelle des
certificats et des rôles portés par le certificat ; le prix est la gestion des certificats sur des équipements qui
n'étaient pas prévus pour cela. C'est pourquoi la segmentation reste la première parade en pratique.

### 9.5 Limites de ce que nous avons montré

- Un seul poste, sans pare-feu ni équipement réseau ; une seule session par scénario, sans répétition des mesures.
- Temps accéléré (1 s réelle = 6 min simulées) : les durées mesurées ne se transposent pas telles quelles.
- Aucun test d'interception du trafic ni de saturation de l'automate.
- Un automate simulé par pymodbus se comporte comme le projet l'écrit, pas comme le micrologiciel d'un fabricant.

## 10. Conclusion

Modbus TCP exécute toute requête bien formée : l'automate ne sait pas qui lui parle. Un intrus peut lire
tout le procédé, arrêter la régulation sans déclencher d'alarme, forcer la tension à la baisse et, surtout,
imposer une consigne plausible que l'opérateur prendra pour un réglage normal. Le bornage dans l'automate
et le choix de placer les mesures en lecture seule limitent les dégâts, mais la vraie protection est sur
le réseau : segmentation, filtrage des écritures et authentification.
