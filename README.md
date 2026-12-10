# Portfolio Optimizer

Servicio REST en Python que estima un portafolio óptimo a partir de retornos diarios.

**Servicio desplegado:** https://portfolio-optimizer-3fv4.onrender.com (docs en `/docs`). Corre en el plan gratis de Render: si estuvo inactivo, la primera llamada puede tardar unos 50 s en despertar.

```bash
curl -X POST https://portfolio-optimizer-3fv4.onrender.com/optimize-portfolio \
  -H "Content-Type: multipart/form-data" \
  -F "file=@example_returns.csv" \
  -F "risk_level=0.12" \
  -F "max_weight=0.15"
```

```json
{ "optimal_portfolio": { "ASSET_B": 0.15, "ASSET_C": 0.15, "ASSET_I": 0.087111, "...": 0.0 } }
```

Los activos con peso 0 no se incluyen en la respuesta. `GET /health` sirve para health checks y `GET /docs` muestra la documentación interactiva (Swagger).

## Entrada

| Parámetro | Tipo | Significado |
|---|---|---|
| `file` | CSV | Primera columna: fecha. Resto: una columna por ticker (el header es el ticker), con retornos diarios simples. |
| `risk_level` | float | Volatilidad anual máxima permitida, en decimal (`0.15` = 15%). |
| `max_weight` | float | Peso máximo por activo, en `(0, 1]`. |

## Método: media-varianza con tope de volatilidad

Resuelvo:

```
max   μᵀw
s.a.  √(wᵀΣw) ≤ risk_level
      Σ wᵢ = 1,   0 ≤ wᵢ ≤ max_weight
```

- **Métrica de riesgo: volatilidad anualizada.** Es la que mejor calza con un parámetro llamado "nivel máximo de riesgo": se explica en una frase a un cliente ("tu portafolio no debería moverse más de X% al año") y es la base de cómo se comunican los perfiles de riesgo en fondos.
- **Criterio de optimalidad: máximo retorno esperado dado ese riesgo.** El usuario fija cuánto riesgo tolera y el servicio busca el mejor retorno dentro de ese límite, que es el punto de la frontera eficiente que corresponde a su perfil. Es más directo que pedirle un coeficiente de aversión al riesgo.
- **Modelo: Markowitz (long-only), con covarianza Ledoit-Wolf.** Markowitz es transparente, rápido y fácil de auditar. Su punto débil conocido es la covarianza muestral, que con muchos activos y pocas observaciones queda mal condicionada y produce pesos extremos. Por eso estimo Σ con shrinkage de Ledoit-Wolf (2004) hacia una identidad escalada, que es estable y no tiene parámetros que calibrar. `max_weight` además actúa como límite de concentración.
- **μ y Σ** se anualizan con 252 días hábiles.

Detalles de implementación:

- Primero calculo el portafolio de mínima varianza. Si su volatilidad ya supera `risk_level`, el problema es infactible y respondo `422` con la volatilidad mínima alcanzable, en vez de devolver un portafolio que no cumple.
- Ese portafolio es también el punto de partida (factible) del optimizador SLSQP de SciPy, con gradientes analíticos.
- Valido que `max_weight × n ≥ 1` (si no, los pesos no pueden sumar 1) y que haya al menos 30 retornos compartidos por activo. Los activos sin historia suficiente se descartan y se usan las fechas comunes.

### Qué mejoraría con más tiempo

- **μ es la parte más ruidosa.** El promedio histórico de retornos es un mal predictor, y Markowitz amplifica ese error. El siguiente paso natural es Black-Litterman: partir de retornos implícitos de equilibrio y mezclar views explícitas.
- **Riesgo de cola.** Ofrecer CVaR (Rockafellar-Uryasev) como métrica alternativa, que es un LP y captura mejor las caídas.
- **Solver convexo** (cvxpy con OSQP o Clarabel) para universos de cientos de activos y restricciones adicionales (sectores, turnover, costos de transacción).

## Correr localmente

```bash
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
pytest -q
```

O con Docker:

```bash
docker build -t portfolio-optimizer .
docker run -p 8000:8000 portfolio-optimizer
```

`example_returns.csv` contiene datos **sintéticos** (10 activos, 500 días) para probar el servicio.

## Tests

`tests/test_api.py` cubre:

- Que los pesos sumen 1 y respeten `max_weight`.
- Que la volatilidad del resultado no supere `risk_level`.
- Que un riesgo más bajo dé una volatilidad más baja.
- Los rechazos `422` (riesgo infactible, `max_weight` imposible, CSV inválido).
- El manejo de valores faltantes.
- Que la covarianza sea simétrica y semidefinida positiva.

Ver también [ARQUITECTURA.md](ARQUITECTURA.md), la respuesta a la pregunta 2.
