# Suivi des positions sur la home page de RTL.be (top 20)

De 06h00 à 22h30 (heure de Bruxelles), toutes les 10 minutes, GitHub télécharge la home de rtl.be et enregistre les 20 premiers articles
dans `data/positions.csv`. Chaque matin vers 6h15, un bilan de la veille est publié sous forme
d'*issue* GitHub (que vous recevez par e-mail), avec un lien vers le rapport interactif.

## Mise en place (une seule fois, environ 5 minutes)

1. **Créer le dépôt** : sur github.com, cliquez sur **+ → New repository**. Nommez-le par exemple
   `rtl-tracker`, choisissez **Public** et cochez *Add a README file*, puis cliquez sur *Create repository*.
   > En public, GitHub Actions est gratuit et illimité. En privé, 06h00-22h30 toutes les 10 min
   > = ~3 100 min/mois, au-delà des 2 000 gratuites : utilisez alors l'intervalle de 20 min
   > indiqué en commentaire en tête de `.github/workflows/rtl-tracker.yml` (~1 600 min/mois).
2. **Envoyer les fichiers** : *Add file → Upload files*, puis glissez **le contenu** du dossier `rtl`
   (pas le dossier lui-même) et cliquez sur *Commit changes*.
   ⚠️ Sur Mac, les éléments `.github` et `.nojekyll` sont masqués dans le Finder : faites **Cmd+Maj+.**
   pour les afficher avant de glisser. Vérifiez ensuite que le dossier `.github/workflows/`
   apparaît bien dans le dépôt.
3. **Autoriser l'écriture** : *Settings → Actions → General → Workflow permissions*, cochez
   **Read and write permissions**, puis cliquez sur *Save*.
4. **Activer la page du rapport** : *Settings → Pages → Source : Deploy from a branch*,
   choisissez la branche **main**, le dossier **/ (root)**, puis cliquez sur *Save*.
5. **Lancer une première capture** : onglet *Actions*, choisissez **Capture home RTL**, puis *Run workflow*.
   Après environ 1 minute, `data/positions.csv` apparaît dans le dépôt.
6. **E-mails** : vérifiez que vous suivez le dépôt (bouton **Watch → All activity**) et que les
   notifications par e-mail sont activées dans *Settings → Notifications* de votre compte.

Le premier bilan complet arrive **le surlendemain matin**, car il faut une journée entière de captures.
Pour tester tout de suite : *Actions → Rapport du matin → Run workflow* et indiquez la date du jour.

## Contenu du bilan du matin
- les articles qui ont été en position n°1, avec les heures ;
- tous les articles passés par le top 20 : meilleure, moyenne et pire position, temps dans le top 20,
  temps en n°1, heure d'entrée et de sortie ;
- le top 5 heure par heure ;
- un lien vers le rapport interactif (graphique des positions, filtre, grille complète).

## Ce qui compte comme position
Le classement suit l'ordre éditorial de la home : `manchette` = n°1, puis `niveau-1`, `niveau-2`,
`horizontal`...
Sont exclus le « Fil info » (flux chronologique automatique), le carrousel vidéo et les menus.
Un article est identifié par son numéro (`.../article/809989`) : si le titre change, le suivi continue.

## Commandes manuelles (facultatif, sur votre ordinateur)
```bash
pip install -r requirements.txt
python rtl_tracker.py snapshot                 # une capture maintenant
python rtl_tracker.py article 809989           # historique d'un article (id ou URL)
python rtl_tracker.py report --date 2026-12-16 # rapport HTML -> reports/
python rtl_tracker.py summary --date hier      # bilan Markdown
```

## Limites
- La précision dépend de l'intervalle entre deux captures : 10 minutes en théorie. GitHub retarde
  parfois les tâches planifiées ; le bilan signale les captures manquantes.
- Les durées sont estimées : chaque capture compte jusqu'à la suivante (au maximum deux fois l'intervalle habituel).
- Si le script trouve moins de 10 articles, la capture échoue (croix rouge dans *Actions*) : la
  structure du site a probablement changé et le parseur doit être adapté.
