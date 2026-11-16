# Parámetros de la política de reclamos.
# Son los números que el grupo tiene que aprobar. Se cambian acá y en ningún otro lado.


# --- Reembolso y reenvío (POL-01 y POL-02) ---

# Días de atraso sobre la fecha estimada a partir de los cuales se admite un reembolso total.
DIAS_ATRASO_REEMBOLSO = 7
    
# Monto en reales por encima del cual decide una persona.
TOPE_REEMBOLSO = 1000.0

# Si el flete se devuelve en cada tipo de reembolso.
FLETE_EN_TOTAL = True
FLETE_EN_PARCIAL = False


# --- Señalar vendedor (POL-03) ---

# Mínimo de reseñas o pedidos para poder marcar a un vendedor.
MIN_MUESTRA_FLAG = 20

# Cuántas veces peor que la plataforma tiene que ser la tasa del vendedor.
MULTIPLO_TASA_FLAG = 2.0


# --- Respuesta al cliente (POL-04) ---

LARGO_MAX_RESPUESTA = 1000


# --- Funcionamiento del agente (G-05) ---

# Cuántas veces puede corregir el LLM una propuesta rechazada antes de escalar.
MAX_REINTENTOS = 2