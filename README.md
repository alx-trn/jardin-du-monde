# Flower World

**Site : https://alx-trn.github.io/jardin-du-monde/**

Flower World : 70 fleurs de 65 pays, dessinées par un script Python (sans bibliothèque). La page Web ressemble à un terminal Python : chaque fleur se construit caractère par caractère en art ASCII coloré. Elle marche hors ligne.

```bash
python3 jardin_du_monde.py --ouvrir          # crée le dossier « jardin » et ouvre la page
python3 jardin_du_monde.py --sortie docs     # régénère le site publié sur GitHub Pages
python3 jardin_du_monde.py --graine 2027 --variantes 8
python3 jardin_du_monde.py --liste
```

Dans la page, tapez `aide()` ou ouvrez le menu : `planter()`, `bouquet("sakura", "lotus")`, `vent()`, `jour()`, `nuit()`, `pluie()`, `automne()`, `quiz()`, `creer(couleur="bleu", petales=7)`, `sauver()`, `photo()`, `herbier()`, `favoris()`, `fleur_du_jour()`, `carnet()`, `zen()` (avec musique douce), `accueil()`, `partager()` (lien vers votre jardin), `enregistrer("nom")` et `jardins()`, `quiz_pays()`, `annuler()`… Dans une fiche, `♪ écouter()` lit la fleur à voix haute. Touchez le sol pour semer une fleur.

Sur iPhone : ouvrir le site dans Safari, Partager, « Sur l’écran d’accueil ». Il marche ensuite en mode avion.
