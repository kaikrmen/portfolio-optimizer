# portfolio-optimizer

Upload daily returns, say how much risk you accept and how much may go into one asset. The API answers with the portfolio that had the highest expected return within those limits, or explains why there is none.

**Live demo:** https://portfolio-optimizer-3fv4.onrender.com (free hosting: after a quiet period the first visit can take about 50 seconds)

![A truck carries a layer cake over a bumpy road. Each layer is an asset, the road is the history of the mixture, and two sliders set the limits](docs/page.png)

This is a demonstration with invented data, not financial advice.

[Leer en español](#en-español)

## In two minutes

**On the page.** Each layer of the cake is an investment and the road is what the whole cake did over two years. It climbs when the mixture earns and gets bumpy when it swings.

1. Move "Shaking you accept" down to 9%. The road is blocked: even the calmest mixture shakes 10.6% a year, and the page says so.
2. Press "Accept 11%". Now there is a cake, but it rolls downhill. In this sample, calm cost money.
3. Move the limit to 16%. The layers change and the road climbs.
4. Move "Thickest layer" down to 5%. Ten layers of 5% are half a cake, whatever the risk.

**From a terminal.**

```bash
curl -O https://portfolio-optimizer-3fv4.onrender.com/example_returns.csv
curl https://portfolio-optimizer-3fv4.onrender.com/optimize-portfolio \
  -F file=@example_returns.csv \
  -F risk_level=0.12 \
  -F max_weight=0.15
```

```json
{"optimal_portfolio": {"ASSET_A": 0.07859, "ASSET_B": 0.15, "ASSET_C": 0.15, "ASSET_D": 0.013142, "...": 0.0}}
```

**On your computer**, with Python 3.13:

```bash
git clone https://github.com/kaikrmen/portfolio-optimizer && cd portfolio-optimizer
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

The page is at http://localhost:8000. `pytest` runs the tests.

## The API

`POST /optimize-portfolio`, as a multipart form:

| Field | Meaning |
| --- | --- |
| `file` | CSV. The first column is the date, every other column is a ticker with simple daily returns (`0.01` is 1%) |
| `risk_level` | Highest annual volatility, as a decimal. `0.15` is 15% |
| `max_weight` | Highest weight of one asset, above 0 and up to 1 |

Assets with weight 0 are left out of the answer.

| Status | When |
| --- | --- |
| `422` | No portfolio can meet the limits, or the file or a number is not usable. `detail` says which, with the nearest limit that works |
| `413` | The file is larger than 20 MB |
| `503` | The solver ran out of time (20 seconds), or too many requests are waiting |

`GET /health` is for health checks and `GET /docs` is the interactive documentation.

## The method

```
maximize    mu'w
subject to  sqrt(w'Sw) <= risk_level
            sum(w) = 1,  0 <= w_i <= max_weight
```

- **Volatility as the risk.** "Your portfolio should not swing more than 15% a year" is a sentence that a client understands, and it fits a parameter called risk level. It treats gains and losses alike, which is its known weakness.
- **Highest return within a limit**, instead of asking for a risk aversion coefficient that nobody knows about themselves.
- **Ledoit-Wolf covariance.** With many assets and few days, the sample covariance is close to singular and the optimizer exploits its errors. Shrinking it toward a scaled identity (Ledoit and Wolf, 2004) keeps it stable and has no parameter to tune.
- **Refusing is a result.** The service first finds the calmest portfolio. If that one already breaks the limit, the answer is `422` with the lowest possible volatility, not the nearest portfolio that ignores the request. The calmest portfolio is also the feasible start for SLSQP.
- `mu` and `S` are annualized with 252 trading days. Assets with fewer than 30 returns are dropped, then only the dates that all remaining assets share are used.

**How I know the optimum is one.** The problem is convex, so a Lagrangian bound limits how much return any other portfolio could add. The tests compute that bound for random markets and fail above 0.01 percentage points a year. This check exists because of a bug: SLSQP sometimes stops at the optimum and reports failure, and the first version then returned the calmest portfolio as if it were the best. In one test case that meant 6% expected return instead of 69%.

## Trade-offs and limits

- **Past averages are poor forecasts.** `mu` is the noisiest input and this model amplifies its errors. `max_weight` limits the damage. Black-Litterman would be the next step for real use.
- **The road on the page is in-sample.** The cake was chosen with the same two years that it drives through. It shows the trade-off, not a track record.
- **No costs, no short positions, no sectors, no turnover.** With those, or with many hundreds of assets, I would move to a dedicated convex solver such as Clarabel.
- **One short history shortens all others**, because only shared dates are used.
- **150 assets and 20,000 rows.** Dense SLSQP slows down quickly beyond that, and the demo runs on a fraction of a CPU.
- **Two optimizations run at a time and eight wait.** There are no accounts and no limit per client.

What this would need to serve real clients is in [docs/architecture.md](docs/architecture.md).

## Security

- Uploads are counted while they arrive, and rows and columns before pandas sees them.
- Every number has to be finite, and a return cannot be below -100%.
- Solving happens outside the event loop with a time limit, so a heavy request does not fail the health check.
- The page loads nothing from other sites and has a strict content policy. Only `/docs` may load Swagger UI from its CDN.
- The container runs as a non-root user. Dependencies, base image and CI actions are pinned by hash.
- Uploaded files are not stored or logged.

## En español

**Qué es.** Subes retornos diarios, dices cuánto riesgo aceptas y cuánto puede ir a un solo activo. La API responde con el portafolio de mayor retorno esperado dentro de esos límites, o explica por qué no existe. Los datos de la demo son inventados y nada de esto es un consejo financiero.

**Pruébalo en dos minutos.** Abre la [página en español](https://portfolio-optimizer-3fv4.onrender.com/?lang=es). Si estaba dormida, la primera visita puede tardar unos 50 segundos. Cada capa del pastel es una inversión y el camino es lo que hizo el pastel completo durante dos años.

1. Baja las sacudidas a 9%. El camino se cierra: hasta la mezcla más tranquila se sacude 10.6% al año.
2. Toca "Aceptar 11%". Ya hay pastel, pero va cuesta abajo.
3. Sube el límite a 16%. Las capas cambian y el camino sube.
4. Baja la capa más gruesa a 5%. Diez capas de 5% son medio pastel, sea cual sea el riesgo.

**En tu computadora.** Necesitas Python 3.13. Ejecuta los comandos de "On your computer" y abre http://localhost:8000/?lang=es. Para usar tus propios datos, envía un CSV con la fecha en la primera columna y una columna de retornos diarios por activo, como en el comando `curl` de arriba.

**El método en una frase.** Optimización media-varianza sin ventas en corto, con un tope de volatilidad anual y covarianza Ledoit-Wolf. El resto del documento, en inglés, explica las decisiones y los límites.

## License

[MIT](LICENSE). The typefaces [Shrikhand](app/static/shrikhand-OFL.txt) and [Alegreya Sans](app/static/alegreya-sans-OFL.txt) are under the SIL Open Font License.
