import os, requests
from dotenv import load_dotenv

load_dotenv()
CLE = os.getenv("TMDB_API_KEY")

url = "https://api.themoviedb.org/3/discover/movie"
params = {"api_key": CLE, "with_watch_providers": 8, "watch_region": "FR", "language": "fr-FR"}

reponse = requests.get(url, params=params)

for film in reponse.json().get("results", []):
    print(film["title"], "-", film["release_date"][:4])