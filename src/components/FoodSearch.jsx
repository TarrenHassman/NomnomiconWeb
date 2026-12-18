import { useState } from 'react'

export const FoodSearch = () => {
  const [ingredients, setIngredients] = useState('')
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const searchRecipes = async (event) => {
    event.preventDefault()

    const terms = ingredients
      .split(',')
      .map((term) => term.trim())
      .filter(Boolean)

    if (terms.length === 0) {
      setError('Enter at least one ingredient.')
      return
    }

    setLoading(true)
    setError('')
    setResults([])

    try {
      const response = await fetch('/api/recommendations/by-ingredients', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ingredients: terms, top_k: 6 }),
      })

      if (!response.ok) {
        throw new Error(`Recipe search failed (${response.status})`)
      }

      const data = await response.json()
      setResults(Array.isArray(data) ? data : [])
      if (!Array.isArray(data) || data.length === 0) {
        setError('No matching recipes found. Try a different ingredient.')
      }
    } catch (requestError) {
      setError(requestError.message || 'Unable to search recipes right now.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="relative z-30 pb-12" aria-labelledby="food-search-heading">
      <div className="mx-auto max-w-5xl rounded-4xl border border-white/70 bg-white/65 px-5 py-8 shadow-2xl shadow-nom-brown/10 backdrop-blur-xl md:px-10">
        <div className="mx-auto max-w-2xl text-center">
          <p className="mb-2 text-sm font-bold uppercase tracking-[0.25em] text-nom-green">Food search</p>
          <h2 id="food-search-heading" className="text-3xl font-bold md:text-4xl">What is in your kitchen?</h2>
          <p className="mt-3 text-nom-brown/70">Enter ingredients separated by commas.</p>

          <form className="mt-6 flex flex-col gap-3 sm:flex-row" onSubmit={searchRecipes}>
            <label className="sr-only" htmlFor="ingredients">Ingredients</label>
            <input
              id="ingredients"
              type="text"
              value={ingredients}
              onChange={(event) => setIngredients(event.target.value)}
              placeholder="chicken, rice, broccoli"
              className="min-w-0 flex-1 rounded-2xl border border-nom-brown/15 bg-white/85 px-5 py-4 text-nom-brown outline-none ring-nom-green/40 placeholder:text-nom-brown/40 focus:ring-4"
            />
            <button
              type="submit"
              disabled={loading}
              className="rounded-2xl bg-nom-brown px-6 py-4 font-bold text-nom-bg transition hover:-translate-y-0.5 hover:bg-nom-brown/90 disabled:cursor-wait disabled:opacity-60"
            >
              {loading ? 'Searching...' : 'Find recipes'}
            </button>
          </form>

          {error && <p className="mt-4 text-sm font-semibold text-red-700" role="alert">{error}</p>}
        </div>

        {results.length > 0 && (
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {results.map((recipe) => (
              <article
                key={recipe.recipe_id || recipe.title}
                className="overflow-hidden rounded-3xl border border-nom-brown/10 bg-white/80 shadow-md shadow-nom-brown/5"
              >
                {recipe.link ? (
                  <img
                    src={recipe.link}
                    alt={recipe.title || 'Recipe'}
                    className="h-44 w-full object-cover"
                    loading="lazy"
                  />
                ) : (
                  <div className="grid h-44 place-items-center bg-nom-green/20 text-5xl" aria-hidden="true">🍽️</div>
                )}
                <div className="p-5">
                  <h3 className="text-lg font-bold leading-tight">{recipe.title}</h3>
                  {recipe.matched_terms?.length > 0 && (
                    <p className="mt-2 text-sm text-nom-brown/65">
                      Matches: {recipe.matched_terms.join(', ')}
                    </p>
                  )}
                  {typeof recipe.score === 'number' && (
                    <p className="mt-3 text-xs font-bold uppercase tracking-wide text-nom-green">Match score {recipe.score}</p>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </div>
    </section>
  )
}
