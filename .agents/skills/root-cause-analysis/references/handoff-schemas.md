# Übergabeformate

Ein Worker liefert pro Auftrag genau ein JSON-Objekt. Eine Markdown-Ausgabe besteht aus genau einem `json`-Codeblock mit diesem Objekt. Der Bericht in `payload.markdown` enthält das ausformulierte Markdown, mit JSON-konform maskierten Zeilenumbrüchen. Der Hub rendert diesen String für den Nutzer.

## Semantik

- Der Hub vergibt Vorfall-ID und Namensraum vor dem Dispatch. ID-Formate sind `E-<namespace>-<number>`, `G-<namespace>-<number>` und `H-<namespace>-<number>`. IDs sind innerhalb eines Vorfalls eindeutig und bleiben über Runden stabil. `round` ist 0 für die erste Erhebung und Synthese, 1 für den ersten Verifier und eine daraus folgende Nachsammlung und Synthese, 2 für den zweiten Verifier. Der Bericht trägt die letzte erreichte Verifizierungsrunde oder 0.
- Ein `finding` verbindet einen Befund mit Evidenz-IDs. Arbeitsaufträge, Vorhersagen und Empfehlungen sind als solche zu formulieren. `unknown`, `null` für unbekannte Zeitgrenzen und leere Listen an dafür vorgesehenen Stellen dokumentieren fehlende Beobachtungen. Erzeuge für entscheidungsrelevante Unbekannte eine Lücke mit konkreter Erhebung. Unbelegte Aussagen werden folglich zu offenen Prüfpunkten.
- `source` benennt den prüfbaren Ursprung inklusive relevanter Instanz, Umgebung oder Repository. `locator` benennt bei Code und Config relativ zum Repo Pfad und Zeilenbereich, ergänzt um Revision oder Kennzeichnung des lokalen Snapshots. Ein Git-Locator enthält den vollen Commit-Hash. Logs, Traces, Metriken und CI verwenden Ereignis-ID, Zeit, Trace/Span-ID oder Run/Job samt Position und erforderlichem Filter. Tickets benötigen Ticket-ID und Kommentar, Feld oder Abschnitt. Bei einer Abfrage enthält `retrieval` den bereinigten Befehl oder die reproduzierbare Query einschließlich Filter und Zeitgrenzen. Bei einem vorliegenden Artefakt enthält es dessen Herkunft und Zugriffspfad.
- `excerpt` enthält höchstens 400 Zeichen und höchstens fünf Zeilen nach Dekodierung. Wähle wenige entscheidungsrelevante Karten pro Auftrag. Größere Dumps bleiben in der Originalquelle. Ein negativer Befund nennt erwarteten Treffer, Filter, Abdeckung und bekannte Einschränkungen. Redaktionen bleiben als solche erkennbar.
- `acquisition.query` enthält einen konkreten geprüften Lese-Befehl, eine Query oder `null`. Bei `null` enthält `target` die exakten benötigten Artefakte und `precondition` die fehlende Voraussetzung. `criteria` nennt die erwartete Entscheidung oder den Befund, den die Erhebung ermöglicht. Bei noch unbekanntem Zeitfenster benenne zuerst den ermittelbaren Zeitanker.
- `test.status` unterscheidet durchgeführte `executed`-Prüfung und blockierte `blocked`-Prüfung. Bei einer durchgeführten Prüfung verweist `observation` auf Evidenz. Jeder `causal_edges`-Eintrag beschreibt genau einen belegten Übergang mit Ausgangspunkt, Ziel und Mechanismus. Stelle unbelegte Übergänge als Lücken dar. `hypothesis_assessments` bildet sämtliche Hypothesen-IDs inklusive der früheren Runden ab. `verification_round` ist 0 bei fehlender gültiger Gegenprüfung. `superseded` kennzeichnet ersetzte Hypothesen.
- Der Hub prüft zusätzlich zur Form die Evidenz- und Lücken-IDs gegen Register und übergebene Karten. Die referenzierten IDs müssen auflösbar sein. Zeitstempel müssen valide sein und die Zeitgrenzen aufsteigend oder gleich. Karten und Prüfungen sind der richtigen Runde und Quelle zuzuordnen. Weitere inhaltliche Regeln stehen in den [Qualitätsgates](quality-gates.md).

## JSON Schema 2020-12

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "required": ["incident_id", "round", "kind", "payload"],
  "additionalProperties": false,
  "properties": {
    "incident_id": { "$ref": "#/$defs/text" },
    "round": { "enum": [0, 1, 2] },
    "kind": { "enum": ["triage", "evidence", "hypotheses", "verification", "report"] },
    "payload": { "type": "object" }
  },
  "oneOf": [
    { "properties": { "kind": { "const": "triage" }, "round": { "const": 0 }, "payload": { "$ref": "#/$defs/triage" } } },
    { "properties": { "kind": { "const": "evidence" }, "round": { "enum": [0, 1] }, "payload": { "$ref": "#/$defs/evidence_payload" } } },
    { "properties": { "kind": { "const": "hypotheses" }, "round": { "enum": [0, 1] }, "payload": { "$ref": "#/$defs/hypotheses_payload" } } },
    { "properties": { "kind": { "const": "verification" }, "round": { "enum": [1, 2] }, "payload": { "$ref": "#/$defs/verification" } } },
    { "properties": { "kind": { "const": "report" }, "payload": { "$ref": "#/$defs/report" } } }
  ],
  "$defs": {
    "text": { "type": "string", "minLength": 1, "pattern": "\\S" },
    "nullable_text": { "anyOf": [{ "$ref": "#/$defs/text" }, { "type": "null" }] },
    "time": { "type": "string", "format": "date-time" },
    "nullable_time": { "anyOf": [{ "$ref": "#/$defs/time" }, { "type": "null" }] },
    "e_id": { "type": "string", "pattern": "^E-[a-z][a-z0-9-]*-[1-9][0-9]*$" },
    "g_id": { "type": "string", "pattern": "^G-[a-z][a-z0-9-]*-[1-9][0-9]*$" },
    "h_id": { "type": "string", "pattern": "^H-[a-z][a-z0-9-]*-[1-9][0-9]*$" },
    "e_ids": { "type": "array", "uniqueItems": true, "items": { "$ref": "#/$defs/e_id" } },
    "g_ids": { "type": "array", "uniqueItems": true, "items": { "$ref": "#/$defs/g_id" } },
    "h_ids": { "type": "array", "uniqueItems": true, "items": { "$ref": "#/$defs/h_id" } },
    "confidence": { "enum": ["BESTÄTIGT", "WAHRSCHEINLICH", "UNBESTÄTIGT / MEHR DATEN NÖTIG"] },
    "finding": {
      "type": "object",
      "required": ["statement", "evidence_ids"],
      "additionalProperties": false,
      "properties": {
        "statement": { "$ref": "#/$defs/text" },
        "evidence_ids": { "$ref": "#/$defs/e_ids", "minItems": 1 }
      }
    },
    "card": {
      "type": "object",
      "required": ["id", "source", "locator", "observed_at", "retrieval", "excerpt", "relevance"],
      "additionalProperties": false,
      "properties": {
        "id": { "$ref": "#/$defs/e_id" },
        "source": { "$ref": "#/$defs/text" },
        "locator": { "$ref": "#/$defs/text" },
        "observed_at": { "$ref": "#/$defs/nullable_time" },
        "retrieval": { "$ref": "#/$defs/text" },
        "excerpt": { "$ref": "#/$defs/text", "maxLength": 400 },
        "relevance": { "$ref": "#/$defs/text" }
      }
    },
    "acquisition": {
      "type": "object",
      "required": ["target", "query", "precondition", "criteria"],
      "additionalProperties": false,
      "properties": {
        "target": { "$ref": "#/$defs/text" },
        "query": { "$ref": "#/$defs/nullable_text" },
        "precondition": { "$ref": "#/$defs/nullable_text" },
        "criteria": { "$ref": "#/$defs/text" }
      },
      "if": { "properties": { "query": { "type": "null" } } },
      "then": { "properties": { "precondition": { "$ref": "#/$defs/text" } } }
    },
    "gap": {
      "type": "object",
      "required": ["id", "question", "blocker", "hypothesis_ids", "evidence_ids", "acquisition"],
      "additionalProperties": false,
      "properties": {
        "id": { "$ref": "#/$defs/g_id" },
        "question": { "$ref": "#/$defs/text" },
        "blocker": { "$ref": "#/$defs/text" },
        "hypothesis_ids": { "$ref": "#/$defs/h_ids" },
        "evidence_ids": { "$ref": "#/$defs/e_ids" },
        "acquisition": { "$ref": "#/$defs/acquisition" }
      }
    },
    "cards": { "type": "array", "items": { "$ref": "#/$defs/card" } },
    "gaps": { "type": "array", "items": { "$ref": "#/$defs/gap" } },
    "triage": {
      "type": "object",
      "required": ["problem", "window", "scope", "reproduction", "evidence", "gaps"],
      "additionalProperties": false,
      "properties": {
        "problem": {
          "type": "object",
          "required": ["actual", "expected", "impact"],
          "additionalProperties": false,
          "properties": {
            "actual": { "$ref": "#/$defs/finding" },
            "expected": { "anyOf": [{ "$ref": "#/$defs/finding" }, { "type": "null" }] },
            "impact": { "anyOf": [{ "$ref": "#/$defs/finding" }, { "type": "null" }] }
          }
        },
        "window": {
          "type": "object",
          "required": ["start", "end", "precision", "evidence_ids"],
          "additionalProperties": false,
          "properties": {
            "start": { "$ref": "#/$defs/nullable_time" },
            "end": { "$ref": "#/$defs/nullable_time" },
            "precision": { "enum": ["exact", "bounded", "unknown"] },
            "evidence_ids": { "$ref": "#/$defs/e_ids" }
          }
        },
        "scope": {
          "type": "object",
          "required": ["components", "environment", "revision", "excluded", "evidence_ids"],
          "additionalProperties": false,
          "properties": {
            "components": { "type": "array", "items": { "$ref": "#/$defs/text" } },
            "environment": { "$ref": "#/$defs/nullable_text" },
            "revision": { "$ref": "#/$defs/nullable_text" },
            "excluded": { "type": "array", "items": { "$ref": "#/$defs/text" } },
            "evidence_ids": { "$ref": "#/$defs/e_ids" }
          }
        },
        "reproduction": {
          "type": "object",
          "required": ["status", "conditions", "evidence_ids"],
          "additionalProperties": false,
          "properties": {
            "status": { "enum": ["observed", "attempted_no_match", "not_attempted", "unknown"] },
            "conditions": { "$ref": "#/$defs/nullable_text" },
            "evidence_ids": { "$ref": "#/$defs/e_ids" }
          }
        },
        "evidence": { "$ref": "#/$defs/cards", "minItems": 1 },
        "gaps": { "$ref": "#/$defs/gaps" }
      }
    },
    "evidence_payload": {
      "type": "object",
      "required": ["lane", "coverage", "evidence", "gaps"],
      "additionalProperties": false,
      "properties": {
        "lane": { "enum": ["code_git", "runtime_logs", "config_dependencies"] },
        "coverage": { "enum": ["complete", "partial", "blocked"] },
        "evidence": { "$ref": "#/$defs/cards" },
        "gaps": { "$ref": "#/$defs/gaps" }
      }
    },
    "hypothesis": {
      "type": "object",
      "required": ["id", "profile", "mechanism", "evidence_ids", "prediction", "falsifier", "discriminating_check"],
      "additionalProperties": false,
      "properties": {
        "id": { "$ref": "#/$defs/h_id" },
        "profile": { "enum": ["most_plausible", "system_config", "environment_timing", "alternative"] },
        "mechanism": { "$ref": "#/$defs/text" },
        "evidence_ids": { "$ref": "#/$defs/e_ids", "minItems": 1 },
        "prediction": { "$ref": "#/$defs/text" },
        "falsifier": { "$ref": "#/$defs/text" },
        "discriminating_check": { "$ref": "#/$defs/acquisition" }
      }
    },
    "hypotheses_payload": {
      "type": "object",
      "required": ["coverage", "hypotheses", "gaps"],
      "additionalProperties": false,
      "properties": {
        "coverage": { "enum": ["full", "limited"] },
        "hypotheses": { "type": "array", "maxItems": 5, "items": { "$ref": "#/$defs/hypothesis" } },
        "gaps": { "$ref": "#/$defs/gaps" }
      },
      "if": { "properties": { "coverage": { "const": "full" } } },
      "then": {
        "properties": {
          "hypotheses": {
            "minItems": 3,
            "allOf": [
              { "contains": { "properties": { "profile": { "const": "most_plausible" } } }, "maxContains": 1 },
              { "contains": { "properties": { "profile": { "const": "system_config" } } } },
              { "contains": { "properties": { "profile": { "const": "environment_timing" } } } }
            ]
          }
        }
      },
      "else": { "properties": { "gaps": { "minItems": 1 } } }
    },
    "test": {
      "type": "object",
      "required": ["method", "status", "observation", "gap_ids"],
      "additionalProperties": false,
      "properties": {
        "method": { "$ref": "#/$defs/text" },
        "status": { "enum": ["executed", "blocked"] },
        "observation": { "anyOf": [{ "$ref": "#/$defs/finding" }, { "type": "null" }] },
        "gap_ids": { "$ref": "#/$defs/g_ids" }
      },
      "if": { "properties": { "status": { "const": "executed" } } },
      "then": { "properties": { "observation": { "$ref": "#/$defs/finding" } } },
      "else": { "properties": { "gap_ids": { "minItems": 1 } } }
    },
    "check": {
      "type": "object",
      "required": ["hypothesis_id", "disposition", "confidence", "tests", "causal_edges", "gap_ids"],
      "additionalProperties": false,
      "properties": {
        "hypothesis_id": { "$ref": "#/$defs/h_id" },
        "disposition": { "enum": ["refuted", "tested", "untested"] },
        "confidence": { "$ref": "#/$defs/confidence" },
        "tests": { "type": "array", "minItems": 1, "items": { "$ref": "#/$defs/test" } },
        "causal_edges": { "type": "array", "items": { "$ref": "#/$defs/finding" } },
        "gap_ids": { "$ref": "#/$defs/g_ids" }
      },
      "allOf": [
        {
          "if": { "properties": { "disposition": { "const": "untested" } } },
          "then": {
            "properties": {
              "gap_ids": { "minItems": 1 },
              "tests": { "items": { "properties": { "status": { "const": "blocked" } } } }
            }
          },
          "else": { "properties": { "tests": { "contains": { "properties": { "status": { "const": "executed" } } } } } }
        },
        {
          "if": { "properties": { "disposition": { "const": "refuted" } } },
          "then": { "properties": { "confidence": { "const": "UNBESTÄTIGT / MEHR DATEN NÖTIG" } } }
        },
        {
          "if": { "properties": { "confidence": { "const": "BESTÄTIGT" } } },
          "then": { "properties": { "disposition": { "const": "tested" }, "causal_edges": { "minItems": 1 } } }
        }
      ]
    },
    "verification": {
      "type": "object",
      "required": ["evidence", "checks", "gaps"],
      "additionalProperties": false,
      "properties": {
        "evidence": { "$ref": "#/$defs/cards" },
        "checks": { "type": "array", "minItems": 1, "items": { "$ref": "#/$defs/check" } },
        "gaps": { "$ref": "#/$defs/gaps" }
      }
    },
    "assessment": {
      "type": "object",
      "required": ["hypothesis_id", "disposition", "confidence", "verification_round"],
      "additionalProperties": false,
      "properties": {
        "hypothesis_id": { "$ref": "#/$defs/h_id" },
        "disposition": { "enum": ["refuted", "tested", "untested", "superseded"] },
        "confidence": { "$ref": "#/$defs/confidence" },
        "verification_round": { "enum": [0, 1, 2] }
      },
      "if": { "properties": { "verification_round": { "const": 0 } } },
      "then": {
        "properties": {
          "disposition": { "enum": ["untested", "superseded"] },
          "confidence": { "const": "UNBESTÄTIGT / MEHR DATEN NÖTIG" }
        }
      }
    },
    "report": {
      "type": "object",
      "required": ["outcome", "hypothesis_assessments", "evidence_ids", "markdown"],
      "additionalProperties": false,
      "properties": {
        "outcome": { "enum": ["confirmed", "inconclusive"] },
        "hypothesis_assessments": { "type": "array", "items": { "$ref": "#/$defs/assessment" } },
        "evidence_ids": { "$ref": "#/$defs/e_ids" },
        "markdown": { "$ref": "#/$defs/text" }
      },
      "if": { "properties": { "outcome": { "const": "confirmed" } } },
      "then": {
        "properties": {
          "evidence_ids": { "minItems": 1 },
          "hypothesis_assessments": {
            "contains": { "properties": { "disposition": { "const": "tested" }, "confidence": { "const": "BESTÄTIGT" } } }
          }
        }
      }
    }
  }
}
```
