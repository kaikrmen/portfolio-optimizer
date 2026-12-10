# Arquitectura para producción

Objetivo: que el optimizador sea una API confiable para clientes, que escale con la demanda y donde cada resultado sea reproducible y auditable.

## Componentes

1. **API Gateway** (AWS API Gateway, o Cloudflare delante de un load balancer). Se encarga de:
   - Autenticación con API keys u OAuth2 por cliente.
   - Rate limiting y cuotas por plan.
   - TLS y límite de tamaño del request.
2. **Servicio API (FastAPI en contenedor)**, sin estado.
   - Valida el CSV y los parámetros.
   - Optimizaciones chicas (hasta unas decenas de activos): responde síncrono en milisegundos.
   - Optimizaciones grandes (cientos de activos, backtests, muchas corridas): crea un *job* y responde `202` con un `job_id`.
3. **Cola de trabajos + workers** (SQS o Redis/Celery). Los workers corren el mismo código de optimización y escalan según el largo de la cola. Así un cliente pesado no bloquea a los demás.
4. **Almacenamiento**:
   - **S3** para los CSV de entrada y los resultados, guardados con hash del archivo.
   - **PostgreSQL** para los jobs y su metadata: cliente, parámetros, versión del modelo, estado, tiempos y resultado.

   Con eso, cada portafolio puede reconstruirse exactamente, algo clave en un contexto regulado.
5. **Cache** (Redis), con llave = hash(CSV) + parámetros + versión del modelo. Mismos inputs dan el mismo resultado sin recalcular.
6. **Frontend opcional** (Next.js) para equipos internos o asesores:
   - Subir datos y mover `risk_level` y `max_weight`.
   - Ver la frontera eficiente.
   - Descargar resultados.

   Consume la misma API pública, sin lógica duplicada.

## Despliegue y operación

- **Contenedores en ECS Fargate o Cloud Run.** No partiría con Kubernetes: para una API sin estado más workers, Fargate o Cloud Run dan autoscaling y despliegues sin operar un clúster. Si el equipo ya opera Kubernetes, migrar después es directo porque todo ya está en contenedores.
- **Infraestructura como código** con Terraform, para replicar staging y producción.
- **CI/CD con GitHub Actions**, en cada PR:
  - lint, type check y tests unitarios.
  - Tests numéricos de regresión contra portafolios conocidos: si un cambio mueve los pesos más allá de una tolerancia, el PR falla.
  - Build de la imagen y deploy automático a staging.
  - Producción con aprobación manual y despliegue gradual (canary), con rollback automático si suben los errores.
- **Versionado del modelo.** Cada respuesta incluye la versión del optimizador. Un cambio de metodología es una versión nueva que puede convivir con la anterior.

## Observabilidad

- Logs estructurados con `job_id` y cliente, más traces con OpenTelemetry.
- Métricas en Grafana o CloudWatch:
  - Latencia p50/p95.
  - Tasa de infactibilidad (`422`).
  - Tiempo del solver.
  - Largo de la cola.
  - Errores por cliente.
- Alertas por SLO (por ejemplo, p95 < 2 s en requests síncronos, error rate < 0.5%), y Sentry para excepciones.

## Seguridad

- Secretos en AWS Secrets Manager.
- Cifrado en reposo (S3, RDS) y en tránsito.
- Política de retención de los archivos de clientes.
- Validación estricta del input: tamaño, columnas y valores numéricos.
- Aislamiento por cliente en datos y cuotas.

## Por qué así

Esta arquitectura separa lo rápido (síncrono) de lo pesado (cola). Hace reproducible cada resultado, con inputs guardados, parámetros y versión del modelo. Además usa servicios administrados para que un equipo chico pueda operarla sin dedicar gente a la infraestructura. Escala horizontalmente sin cambios de código, porque la API y los workers no guardan estado.
