import catalog

print("Total movies:", len(catalog.MOVIES))

print("\nFirst movie:")
print(catalog.MOVIES[0]["title"])

print("\nMovie lookup:")
print(catalog.get_movie("avengers-doomsday"))

print("\nSearch result count:")
print(len(catalog.search_movies(status="now")))