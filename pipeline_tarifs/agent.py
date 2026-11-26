"""Mode API (idée finale) : le LLM produit le plan, le programme l'exécute, les erreurs lui sont renvoyées.

Même prompt (prompt.py) et même exécuteur (plan.py) que le mode claude.ai (preparer / importer-plan) :
seule la façon de transporter le texte change. Non testé sans clé API.

Évolution prévue : exposer l'extraction (script_extractor_values.py) comme outil (serveur MCP) que le LLM
appelle lui-même sur chaque feuille Excel ; le programme garde la main sur la recopie des nombres.
"""

import os

from . import plan

MODELE = os.environ.get("MODELE_AGENT", "claude-sonnet-5-5")
OUTIL = "proposer_plan"
ESSAIS = 3


def proposer_plan(esp, texte_prompt, client=None):
    """Renvoie un plan exécutable sans erreur, ou lève plan.ErreurPlan après ESSAIS tentatives."""
    if client is None:
        import anthropic  # import local : le pipeline fonctionne sans l'API

        client = anthropic.Anthropic()
    outil = {"name": OUTIL, "description": "Propose le plan de référencement (structure, règles, confiance).",
             "input_schema": plan.schema_plan()}
    messages = [{"role": "user", "content": texte_prompt}]
    erreurs = []
    for _ in range(ESSAIS):
        rep = client.messages.create(model=MODELE, max_tokens=16000, system="Tu réponds en appelant l'outil proposer_plan.", tools=[outil],
                                     tool_choice={"type": "tool", "name": OUTIL}, messages=messages)
        bloc = next(b for b in rep.content if b.type == "tool_use")
        try:
            plan.executer(bloc.input, esp.extraits(), esp.documents(), esp.sources_excel())
            return bloc.input
        except plan.ErreurPlan as e:
            erreurs = e.erreurs
        messages.append({"role": "assistant", "content": rep.content})
        messages.append({"role": "user", "content": [{
            "type": "tool_result", "tool_use_id": bloc.id, "is_error": True,
            "content": "Le plan est refusé. Corrige ces erreurs et renvoie le plan complet :\n" + "\n".join(erreurs)}]})
    raise plan.ErreurPlan([f"pas de plan valide après {ESSAIS} essais"] + erreurs)
