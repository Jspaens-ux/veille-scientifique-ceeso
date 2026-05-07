Tu vas construire un assistant de veille scientifique automatisé.

Fonctions à implémenter :

1. Recherche articles via API :
   - PubMed
   - Europe PMC
   - CrossRef

2. Filtrage :
   - date (7 jours)
   - type d’étude
   - pertinence

3. Analyse avec Claude :
   - utiliser CLAUDE.md

4. Génération rapport :
   - utiliser WEEKLY_REPORT_PROMPT.md

5. Envoi :
   - Gmail API
   - créer email automatique

6. WhatsApp :
   - Twilio API
   - message notification

7. Mensuel :
   - interaction WhatsApp
   - génération newsletter via NEWSLETTER_PROMPT.md

Contraintes :

- aucune invention de source
- logs obligatoires
- gestion erreurs API
- architecture modulaire

Langage recommandé : Python
