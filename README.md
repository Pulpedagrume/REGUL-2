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

## Structure du projet

```
demomodbus/
|-- config.py              reglages communs (port, cycle, prises, reglages de l'automate)
|-- serveur.py             carte memoire Modbus (adresses), serveur, aides de lecture et d'ecriture
|-- automate.py            l'automate : serveur + logique de regulation (a lancer en premier)
|-- Simulation.py          le poste : charge, reseau HTB, transformateur, regleur (client Modbus)
|-- lire.py                IHM en console : affichage, commandes et reglages
|-- table-adresses.csv     la carte memoire sous forme de tableau
|-- node-red/
|   `-- flux-regulation.json   IHM Node-RED a importer
|-- documentation.pdf      explication de chaque partie, schemas, simplifications, import
|-- pyproject.toml         dependances (pymodbus), Python 3.13
`-- README.md
```

Les trois programmes ne se parlent qu'à travers la mémoire Modbus de l'automate :

```
Simulation  <---->  MEMOIRE MODBUS (dans l'automate)  <---->  IHM (Node-RED ou lire.py)
```

## Lancer le projet

Trois terminaux, dans cet ordre :

```
uv run automate.py        # en premier : il heberge la memoire Modbus (port 502)
uv run Simulation.py
uv run lire.py            # ou l'IHM Node-RED
```

Pour l'IHM Node-RED : lancer `node-red`, importer `node-red/flux-regulation.json` (menu, Importer), déployer,
puis ouvrir http://127.0.0.1:1880/dashboard/regulation.

## Modèle complet de la simulation (vie réelle)

Au démarrage : 15 janvier à 6 h, prise 9. Une seconde réelle vaut 6 minutes simulées (une journée dure 4 minutes) et le
calendrier avance de 15 jours à chaque journée simulée. Les aléas $a_1$ et $a_2$ sont des marches aléatoires lentes
comprises entre $-1$ et $+1$.

$$
\begin{aligned}
S(\text{jour}) &= 0{,}6 + 0{,}2 \times \left(1 + \cos \frac{2\pi\,(\text{jour} - 15)}{365}\right) \
\
I_{\text{charge}} &= \max\left(100,\; 950 \times P(h) \times S(\text{jour}) + 50\,a_1\right) \quad \text{(en A)} \
\
U_{HTB} &= 64 - 2 \times P(h) + a_2 \quad \text{(en kV)} \
\
U_{HTA} &= 20 \times \frac{U_{HTB}}{63} \times \left(1 + 0{,}0125 \times (\text{prise} - 9)\right) - 0{,}001 \times I_{\text{charge}} \quad \text{(en kV)}
\end{aligned}
$$

$P(h)$ est la courbe type de la journée, heure par heure : 0,55 à minuit, creux de 0,45 vers 4 h, pointe du matin à 0,85,
pointe du soir à 1,00 vers 19 h. $S$ vaut 1 à la mi-janvier (chauffage électrique) et 0,6 à la mi-juillet.

## Régulation

L'automate compare la tension à deux seuils calculés à partir de la consigne et de la bande morte :

$$
U_{bas} = U_{consigne} \times \left(1 - \frac{b}{100}\right) \qquad U_{haut} = U_{consigne} \times \left(1 + \frac{b}{100}\right)
$$

Par défaut : consigne 20 500 V, bande $b = 1\,\%$ (soit 20 295 à 20 705 V). Hors des seuils, il attend $T_1 = 10$ s pour la
première manoeuvre, puis $T_2 = 5$ s pour les suivantes, avant de monter ou descendre d'une prise. La bande ne peut pas
descendre sous 0,7 % : une prise vaut 1,25 % et le régleur pomperait sans fin.

Voir `documentation.pdf` pour le détail des étapes, de la carte mémoire (`table-adresses.csv`) et de l'IHM.
