"""
Distância e localização APROXIMADA, para a busca "perto de mim".

PRIVACIDADE (LGPD, art. 6º, III - necessidade): para dizer "está a 5 km" não
precisamos saber em que casa a pessoa mora. Por isso toda coordenada é
ARREDONDADA para 2 casas decimais antes de ser usada ou guardada:
0,01 grau de latitude ≈ 1,1 km. Fica só "o quarteirão grande" (uma área de
mais ou menos 1 km), nunca o endereço.

Um efeito disso: a distância mostrada tem erro de até ~1,5 km. Para escolher
entre "até 5 km" e "até 20 km", não faz diferença.
"""
import math

CASAS_DECIMAIS = 2  # ≈ 1,1 km
RAIO_DA_TERRA_KM = 6371.0


def arredondar(coordenada: float) -> float:
    return round(coordenada, CASAS_DECIMAIS)


def distancia_km(lat1: float | None, lon1: float | None, lat2: float | None, lon2: float | None) -> float | None:
    """
    Distância "em linha reta" entre dois pontos do globo (fórmula de Haversine).
    Nas ruas o caminho é maior, mas para um filtro "até X km" a reta basta.
    Devolve None se faltar alguma coordenada (quem não ativou a localização).
    """
    if None in (lat1, lon1, lat2, lon2):
        return None
    fi1, fi2 = math.radians(lat1), math.radians(lat2)
    delta_fi = math.radians(lat2 - lat1)
    delta_lambda = math.radians(lon2 - lon1)
    a = math.sin(delta_fi / 2) ** 2 + math.cos(fi1) * math.cos(fi2) * math.sin(delta_lambda / 2) ** 2
    return 2 * RAIO_DA_TERRA_KM * math.asin(math.sqrt(a))
