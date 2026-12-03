# Expresiones en portugués → tipo de reclamo

Las reseñas de Olist están en portugués de Brasil, muchas veces con errores de tipeo y sin tildes ("nao recebi", "nao chegou"). Esta tabla es una guía, no una lista cerrada: leé la frase completa antes de clasificar.

## Por tipo de reclamo

| `tipo_reclamo` | Expresiones típicas | Traducción |
|---|---|---|
| `no_recibido` | "não recebi", "não chegou", "ainda não recebi", "até agora nada", "produto não entregue", "nunca chegou" | No me llegó |
| `demora` | "atrasou", "demorou muito", "atraso na entrega", "chegou depois do prazo", "fora do prazo" | Llegó tarde |
| `faltan_items` | "faltou", "veio só 1", "recebi apenas", "veio incompleto", "faltando peças", "comprei 3 e chegou 1" | Faltan cosas |
| `danado` | "veio quebrado", "chegou quebrado", "danificado", "amassado", "rachado", "embalagem violada" | Llegó roto |
| `producto_incorrecto` | "veio errado", "produto diferente do que comprei", "cor errada", "tamanho errado", "mandaram outro produto" | Me mandaron otra cosa |
| `calidad` | "qualidade ruim", "material fraco", "péssima qualidade", "não funciona direito", "parou de funcionar" | Es malo |
| `sin_reclamo` | "adorei", "chegou rápido", "recomendo", "tudo certo", "ótimo produto", "muito bom" | No hay queja |

## Casos que se confunden

- **"Chegou, mas demorou"** → `demora`, no `no_recibido`. Llegó.
- **"Ainda não chegou e já passou o prazo"** → `no_recibido`. Todavía no llegó; el atraso se mide con las fechas.
- **"Diferente da foto" / "diferente do anúncio"**: si es otro producto, `producto_incorrecto`; si es el mismo producto pero peor de lo esperado, `calidad`.
- **"Com defeito"**: si el problema es físico (roto, golpeado), `danado`; si es de funcionamiento, `calidad`.
- **Puntaje bajo y texto positivo** ("adorei, chegou antes do prazo") → `sin_reclamo`. El cliente pudo equivocarse de estrellas.

## Expresiones que no cambian el tipo, pero importan

| Expresión | Qué significa | Qué hacer |
|---|---|---|
| "não tenho com quem falar", "ninguém responde", "sem retorno" | No consigue atención | Tenerlo en cuenta en la respuesta al cliente |
| "quero meu dinheiro de volta", "quero o estorno" | Pide reembolso | El cliente lo pide, pero la política decide si corresponde |
| "vou processar", "Procon", "Reclame Aqui", "advogado" | Amenaza legal o denuncia pública | Fuera del alcance de esta versión: clasificá el reclamo como siempre y mencionalo en la `justificacion` |
