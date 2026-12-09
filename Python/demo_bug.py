def chercher_film(cur, titre):
    # Injection SQL : la requête est construite avec une f-string
    cur.execute(f"SELECT * FROM films WHERE titre = '{titre}'")
    # Plante si aucun film n'est trouvé (liste vide)
    return cur.fetchall()[0]


def note_moyenne(notes):
    # Division par zéro si la liste est vide
    return sum(notes) / len(notes)