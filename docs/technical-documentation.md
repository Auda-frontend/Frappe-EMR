**RWANDA NCD  
CLINICAL DECISION SUPPORT SYSTEM**

Technical Architecture and Developer Handover Guide

System overview • Component responsibilities • Data and request flows •
EMR customisations • Deployment • Extension guide

Prepared for technical onboarding and ongoing maintenance  
Health Builders \| AI & Digital Innovation  
Version 1.1 \| 22 December 2026

# Document control

| **Item**             | **Description**                                                                                                                                                                                                                                                                       |
|----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Purpose              | Explain the system architecture, component responsibilities, communication paths, clinical workflow, key source files and extension points for developers.                                                                                                                            |
| Audience             | Developers maintaining the Rwanda EMR, the NCD CDS service, rules engine, retrieval service and deployment environment.                                                                                                                                                               |
| System scope         | Frappe Healthcare v15 Rwanda implementation and the separate NCD CDS service for hypertension and diabetes.                                                                                                                                                                           |
| Current architecture | Rwanda-specific customisations currently run in the Frappe Healthcare fork. The separate NCD-CDS-System service is maintained in its own Git repository. The ncds_emr app is a development relocation in the clone at emr-clone.localhost, not the confirmed production architecture. |
| Source baseline      | Prepared from the supplied technical documentation dated 22 December 2026. File paths and implementation status should be checked against the active repository before making changes.                                                                                                |

# Contents

- 1\. System purpose and boundaries

- 2\. Architecture at a glance

- 3\. Runtime components and communication

- 4\. EMR patient journey

- 5\. AI decision-support request lifecycle

- 6\. Data contract and clinical rule mapping

- 7\. Rwanda-specific EMR customisations and file map

- 8\. Hooks, DocTypes and lifecycle behaviour

- 9\. Clone architecture: relocation to ncds_emr

- 10\. Configuration and deployment

- 11\. Testing and verification strategy

- 12\. Operational constraints and known gaps

- 13\. Developer change guide

# 1. System purpose and boundaries

The Rwanda NCD Clinical Decision Support (CDS) system integrates
guideline-based clinical decision support into a Frappe Healthcare
electronic medical record (EMR). Its initial clinical scope is
hypertension and diabetes. The EMR supports the patient-care workflow,
while a separate AI service evaluates consultation data using
deterministic clinical rules and provides explanatory text.

## 1.1 Main responsibilities

| **Component**                  | **Primary responsibility**                                                                                                                    | **Does not own**                                             |
|--------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------------------------------|
| Rwanda EMR (Frappe Healthcare) | Patient registration, triage, orientation, queues, consultation, prescriptions, laboratory, pharmacy, billing and user interaction.           | Clinical rule execution for NCD recommendations.             |
| FastAPI CDS backend            | API boundary, request validation and transformation, rules invocation, facility filtering, guideline retrieval and explanation orchestration. | Final clinical decisions.                                    |
| Drools rules engine            | Deterministic evaluation of hypertension and diabetes inputs and generation of structured clinical decisions.                                 | User interface or free-form explanation.                     |
| Qdrant retrieval service       | Vector search over indexed guideline passages to supply relevant context for explanations.                                                    | Determining the patient's diagnosis or treatment.            |
| Language model                 | Converts rule-generated recommendations and retrieved context into clinician-facing and patient-facing explanations.                          | Creating or changing the underlying clinical recommendation. |
| PostgreSQL                     | Persistent relational data for the AI project and its supporting application data.                                                            | Frappe's clinical record database.                           |

## 1.2 Clinical authority and decision ownership

Drools is the source of the structured clinical recommendations. The
language model is an explanation component; it must not be treated as
the clinical decision-maker. The clinician reviews the recommendations,
applies clinical judgement and selects the final diagnosis,
investigations and treatment. The EMR records the clinician's decisions.

## 1.3 Project boundaries

- The EMR and NCD CDS service are maintained as separate projects in
  separate Git repositories and are started independently. The NCD CDS
  service is maintained in the NCD-CDS-System repository.

- The EMR communicates with the AI service through a configured HTTP
  endpoint.

- The React/web frontend in the NCD-CDS-System repository is a separate
  development interface. The clinical workflow documented here is
  initiated from the Frappe Patient Encounter in the EMR.

- The current EMR implementation is based on a Frappe Healthcare fork. A
  separate development clone is being used to explore moving
  Rwanda-specific functionality into the ncds_emr app. The clone runs on
  emr-clone.localhost; this is a development environment, not a
  production deployment.

# 2. Architecture at a glance

> CLINICIAN  
> \|  
> v  
> FRAPPE HEALTHCARE — RWANDA EMR  
> Patient / Triage / Orientation / Queue / Patient Encounter  
> \|  
> \| AI Decision Support action  
> \| HTTP POST /api/v1/cds/evaluate-direct  
> v  
> FASTAPI CDS BACKEND  
> Request validation and mapping  
> \| \|  
> \| +--\> FACILITY FORMULARY FILTER  
> \|  
> +--\> DROOLS INTEGRATION  
> \| \|  
> \| v  
> \| JAVA 21 RULES JAR  
> \| HypertensionRules.drl / DiabetesRules.drl  
> \|  
> +--\> EXPLANATION SERVICE  
> \|  
> +--\> QDRANT: guideline passage retrieval  
> \|  
> +--\> GROQ API: language-model explanation  
> \|  
> v  
> STRUCTURED RESPONSE  
> Decisions + explanations + warnings  
> \|  
> v  
> FRAPPE DIALOG  
> Clinician reviews and selects items  
> \|  
> +--\> selected medicines/tests copied into draft encounter  
> \|  
> v  
> CLINICIAN EDITS AND SUBMITS ENCOUNTER

The diagram shows the logical request path. The rules engine and
explanation service are distinct branches of backend processing: the
explanation service receives the rule decisions and relevant guideline
context; it does not replace the rules engine.

## 2.1 Technology stack

| **Layer**        | **Technology**                                  | **Role**                                          |
|------------------|-------------------------------------------------|---------------------------------------------------|
| EMR              | Frappe v15, ERPNext v15, Healthcare v15         | Clinical workflow and records.                    |
| API              | Python, FastAPI                                 | Receives CDS requests and coordinates processing. |
| Rules            | Drools, Java 21, executable JAR                 | Deterministic clinical rule evaluation.           |
| Retrieval        | Qdrant; nomic-ai/nomic-embed-text-v1.5          | Vector index and retrieval of guideline passages. |
| Language model   | Groq API; configured model openai/gpt-oss-20b   | Explanation generation.                           |
| Data and support | PostgreSQL, Adminer                             | Relational storage and database inspection.       |
| Runtime          | Docker Compose plus a separate Qdrant container | Runs the AI service components.                   |

# 3. Runtime components and communication

| **Component**                 | **Runtime location / port**                        | **Communication**                                                                          |
|-------------------------------|----------------------------------------------------|--------------------------------------------------------------------------------------------|
| Frappe bench                  | WSL Ubuntu; local bench commonly uses port 8000    | Browser communicates with Frappe. Frappe sends CDS requests to the AI backend.             |
| FastAPI backend (cds_backend) | Docker; host port 8001, container port 8000        | Receives the EMR request and calls Drools, Qdrant and Groq as required.                    |
| Drools JAR                    | Inside backend container; launched using Java 21   | Backend passes a JSON input file/structure to the runner and reads structured rule output. |
| Qdrant                        | Docker; ports 6333 and 6334; collection rag_corpus | Explanation service queries vector points for guideline passages.                          |
| Groq API                      | External service                                   | Receives explanation-generation requests from the backend.                                 |
| PostgreSQL / Adminer          | Docker; ports 5432 and 8080                        | Database and browser-based database administration.                                        |
| AI project frontend           | Docker; port 80                                    | Separate project interface; not the main Frappe clinical workflow.                         |

Important port distinction: the Frappe bench on port 8000 is not the AI
backend. The EMR should address the backend through the configured
rw_cds_url, normally http://127.0.0.1:8001 in the documented local
setup.

## 3.1 Connection between EMR and AI service

Each Frappe site stores the AI service address in site_config.json using
the rw_cds_url setting. An optional rw_cds_api_key is sent as a Bearer
token. The EMR request timeout is documented as 110 seconds to
accommodate explanation generation.

> bench --site \<site\> set-config rw_cds_url http://127.0.0.1:8001  
> bench restart

## 3.2 AI service dependencies

- The backend container requires Java 21 and the compiled rules JAR.

- Qdrant must be running and the rag_corpus collection must be
  available.

- The embedding model is loaded by the backend environment; the hf_cache
  named volume retains downloaded model files.

- The Groq API key is supplied through environment configuration and
  must not be committed to source control. The NCD CDS service has its
  own repository and deployment configuration, separate from the EMR
  repository.

# 4. EMR patient journey

The patient workflow is registration → triage → orientation to a service
unit and queue → consultation → follow-up. Rwanda-specific behaviour is
currently wired into the Healthcare fork through hooks and supporting
modules.

| **Stage**         | **User action and system behaviour**                                                                                                                                                                                 | **Primary files**                                                                            | **Main records**                             |
|-------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------|----------------------------------------------|
| Registration      | Staff create the Rwanda Patient record and capture identifiers and registration information.                                                                                                                         | rwanda_registration.py; patient/patient_rw_registration.js                                   | Patient                                      |
| Triage            | Nurse records observations and chief complaint. Age-specific Adult, Child, Infant and Maternity forms synchronise values into the single Triage Assessment. TEWS is calculated and the triage category is displayed. | rwanda_triage/setup.py; form_sync.py; scoring.py; tews.py; doctype/triage_assessment/        | Triage Assessment; Vital Signs               |
| Orientation       | Triage colour is mapped to queue priority. Staff select a destination service unit and submit the orientation.                                                                                                       | doctype/internal_orientation/internal_orientation.py                                         | Internal Orientation                         |
| Queue             | Staff view the service queue and use Proceed, Open or No Show. Proceed creates or reopens the linked encounter.                                                                                                      | queue_api.py; doctype/queue/queue_list.js; queue_encounter.py                                | Queue; Patient Encounter                     |
| Consultation      | Clinician reviews the triage summary and prefilled vital signs, records history, findings, diagnosis, tests and prescriptions.                                                                                       | rwanda_consultation.py; rwanda_opd.py; rwanda_vitals_prefill.py; patient_encounter_rw_opd.js | Patient Encounter                            |
| Orders            | Laboratory tests and prescriptions are created from the consultation. Pharmacy and dispensing workflows process medication orders.                                                                                   | rwanda_lab.py; rwanda_pharmacy.py; rwanda_dispensing_stock.py                                | Lab Test; Medication Dispensing              |
| Billing and stock | Invoices are linked to consultation and dispensing. Stock requests, receiving and distribution follow Rwanda-specific validation.                                                                                    | rwanda_billing.py; rwanda_distribution.py; rwanda_receiving.py                               | Sales Invoice; Stock Entry; Material Request |
| Follow-up         | Follow-up details are recorded on the encounter.                                                                                                                                                                     | rwanda_consultation.py; patient_encounter.js                                                 | Patient Encounter                            |

## 4.1 Workflow hand-offs

1.  Saving a Triage Assessment starts the linked queue-entry process.

2.  Submitting an Internal Orientation creates a destination Queue entry
    through queue_api.create_queue_entry.

3.  Selecting Proceed calls queue_api.get_or_create_encounter. The
    function creates or reopens the Patient Encounter and links it to
    the queue entry.

4.  During encounter validation, triage vital signs are copied into the
    consultation by rwanda_vitals_prefill.py. The clinician can edit the
    copied values.

5.  Completing the encounter closes the associated queue entry through
    rwanda_opd.complete_for_encounter.

The AI request reads clinical values from the Patient Encounter, not
directly from the original triage record. This makes the encounter the
source of the consultation snapshot sent to the CDS service.

## 4.2 Current workflow limitations

- Patient registration does not automatically create a triage or queue
  record.

- NCD classification and automatic routing at orientation are not
  implemented; the destination is selected during orientation.

- NCD follow-up details can be recorded, but automated reminders and
  overdue processing are not implemented.

# 5. AI decision-support request lifecycle

The CDS flow starts only when the clinician clicks AI Decision Support
on a Patient Encounter. It does not run automatically when the encounter
is saved or submitted.

> Clinician clicks AI Decision Support  
> \|  
> v  
> Client Script saves draft if required  
> \|  
> v  
> rwanda_cds.get_defaults -\> dialog defaults  
> \|  
> v  
> rwanda_cds.evaluate -\> build_payload  
> \|  
> v  
> POST {rw_cds_url}/api/v1/cds/evaluate-direct  
> \|  
> v  
> FastAPI cds_routes.py  
> \|  
> +--\> drools_integration.py -\> Java rules JAR  
> \|  
> +--\> eml_formulary_filter.py -\> facility availability filter  
> \|  
> +--\> llm_service.py -\> Qdrant retrieval -\> Groq explanation  
> \|  
> v  
> Response: decisions, explanations, warnings  
> \|  
> v  
> EMR displays result; clinician selects Add selected  
> \|  
> v  
> Chosen medicines/tests copied to draft encounter

## 5.1 EMR-side sequence

| **Step**                 | **File / function**                                                              | **Responsibility**                                                                                                                               |
|--------------------------|----------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------|
| 1\. Button installation  | healthcare/healthcare/rwanda_cds.py: install_rwanda_cds and \_install_cds_script | Installs the Client Script that exposes AI Decision Support on Patient Encounter.                                                                |
| 2\. Dialog defaults      | rwanda_cds.get_defaults                                                          | Returns current consultation context and dialog defaults.                                                                                        |
| 3\. Payload construction | rwanda_cds.evaluate and build_payload                                            | Builds the request from encounter vitals, complaint, glucose/HbA1c, current prescriptions, facility level and clinician-confirmed dialog inputs. |
| 4\. HTTP request         | rwanda_cds.py                                                                    | Posts to /api/v1/cds/evaluate-direct and handles response or connection errors.                                                                  |
| 5\. Result selection     | Client Script installed by rwanda_cds.py                                         | Displays decisions and explanations; copies clinician-selected medicine and test rows into the draft encounter.                                  |

## 5.2 Backend-side sequence

| **File**                                     | **Responsibility**                                                                                                                                             |
|----------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------|
| backend/app/routes/cds_routes.py             | Defines evaluate-direct endpoint and orchestrates the request, rule evaluation, facility filtering and explanation loop.                                       |
| backend/app/services/drools_integration.py   | Maps the incoming payload into the Java runner's input format and launches the Drools JAR.                                                                     |
| backend/app/services/eml_formulary_filter.py | Removes medicines or items that are not available at the relevant facility level.                                                                              |
| backend/llm_service.py                       | Retrieves guideline context from Qdrant, calls Groq to generate explanations and provides a rules-based fallback when the model returns no usable explanation. |
| drools-engine/.../HypertensionRules.drl      | Contains hypertension decision rules.                                                                                                                          |
| drools-engine/.../DiabetesRules.drl          | Contains diabetes decision rules.                                                                                                                              |
| drools-engine/.../DroolsJsonRunner.java      | Reads the JSON input and maps values into the Java patient data model used by the rules.                                                                       |

## 5.3 Response and clinician control

The backend returns structured decisions, explanations and warnings. The
EMR renders these in the decision-support dialog, including a “Why”
explanation panel. The clinician chooses which suggested medicines and
tests to add. Selected items are copied into the draft encounter; the
clinician can edit the encounter and submits it through the normal EMR
workflow.

If explanation generation is disabled or fails to return usable text,
the service can return a rules-based automatic summary. Such a fallback
must be distinguishable from a model-generated explanation.

# 6. Data contract and clinical rule mapping

The EMR payload is organised into sections including demographics,
consultation, medicalHistory, socialHistory, physicalExamination and
investigations. The backend converts the payload into the input format
consumed by the Java rules runner. DroolsJsonRunner.java constructs the
Java PatientData object by explicitly reading the supported fields.

| **Patient Encounter source**                    | **Payload field**                                                                                                                                      | **Clinical use**                                                                 |
|-------------------------------------------------|--------------------------------------------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------|
| Systolic and diastolic BP (systole, diastole)   | physicalExamination.systole / diastole                                                                                                                 | Hypertension stage and urgency.                                                  |
| Pulse, respiratory rate, temperature, SpO2      | pulse, respirationRate, temperature, spO2                                                                                                              | Emergency checks.                                                                |
| Height, weight and BMI                          | height, weight, bmi                                                                                                                                    | Overweight and obesity flags.                                                    |
| Random glucose, fasting glucose, HbA1c and unit | investigations.randomGlucose, fastingGlucose, hba1c                                                                                                    | Diabetes diagnosis and stage logic; mmol/L is converted to mg/dL where required. |
| Current prescription rows                       | medicalHistory.currentMedications                                                                                                                      | Treatment stage and avoiding duplicate advice.                                   |
| Clinician dialog selections                     | hypertension, diabetes, diabetesSymptoms, familyHistoryDiabetes, diabetesOnset, ketoacidosisHistory, autoimmuneDisease, dangerSigns and related fields | Classification and emergency rules.                                              |
| Facility level                                  | consultation.facility_level                                                                                                                            | Facility-level medicine availability filtering.                                  |

When a value is available on the consultation, it is used; otherwise the
relevant encounter lab result may be used. The rules runner reads fields
explicitly. A field present in the backend payload but not mapped in
DroolsJsonRunner.java will not influence the rules.

## 6.1 Hypertension rules

HypertensionRules.drl contains the blood-pressure staging, urgency and
emergency checks, and recommendations for medicines and investigations.
The rules should be reviewed periodically during clinical check-in
meetings. Any proposed changes to thresholds, medicines or referral
criteria must be reviewed with the appropriate clinical stakeholders
before implementation.

## 6.2 Diabetes rules

DiabetesRules.drl contains the diabetes diagnosis, type, stage,
emergency, comorbidity and care recommendation logic. The file has
remained unchanged across the project versions. If diabetes staging or
recommendations behave differently between versions, first compare the
payload sent by the EMR, the backend mapping and the fields read by
DroolsJsonRunner.java. A difference in behaviour should not be
attributed to a change in the rules file unless the deployed file has
been shown to differ. The documented diagnosis thresholds include
fasting glucose ≥126 mg/dL, random glucose ≥200 mg/dL with symptoms, or
HbA1c ≥6.5%. The known-diabetes dialog selection alone does not
establish a new diagnosis.

Clinical rules are safety-critical. Do not change thresholds, medication
logic or referral criteria without clinical review and approval. Keep
the rule test cases aligned with the exact deployed JAR.

# 7. Rwanda-specific EMR customisations and file map

The current EMR is a fork of Frappe Healthcare v15. Upstream Healthcare
DocTypes are retained and Rwanda-specific behaviour is added through
custom fields, Property Setters, Client Scripts, hooks, Python modules
and selected new DocTypes. The source documentation records 157 custom
fields in the exported custom_field.json fixture, including fields on
Patient, Patient Encounter, Vital Signs and Sales Invoice.

| **Feature area**        | **Main implementation files / locations**                                                                           | **Purpose**                                                                                                    |
|-------------------------|---------------------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------------------------------|
| Registration            | rwanda_registration.py; patient/patient_rw_registration.js                                                          | Rwanda-specific patient registration logic, identifiers, layout and field behaviour.                           |
| Triage                  | rwanda_triage/setup.py; form_sync.py; scoring.py; tews.py; doctype/triage_assessment/                               | Single Triage Assessment workflow, age-specific form synchronisation and TEWS calculation.                     |
| Orientation and queue   | doctype/internal_orientation/internal_orientation.py; queue_api.py; doctype/queue/queue_list.js; queue_encounter.py | Colour-to-priority mapping, destination queue creation, queue actions and encounter hand-off.                  |
| Consultation / OPD      | rwanda_opd.py; rwanda_consultation.py; rwanda_vitals_prefill.py; patient_encounter_rw_opd.js                        | OPD fields, consultation validation, triage summary, vital-sign prefill and follow-up fields.                  |
| Facility configuration  | rwanda_facility.py                                                                                                  | Resolves the facility level for the current site and supplies it to CDS processing.                            |
| AI Decision Support     | rwanda_cds.py                                                                                                       | Installs the CDS action, opens the dialog, builds the request, calls the backend and handles selected results. |
| Laboratory              | rwanda_lab.py                                                                                                       | Rwanda-specific lab workflow and validation.                                                                   |
| Pharmacy and dispensing | rwanda_pharmacy.py; rwanda_dispensing_stock.py                                                                      | Prescription and dispensing workflow, including dispensing creation on encounter submission.                   |
| Stock and distribution  | rwanda_distribution.py; rwanda_receiving.py                                                                         | Stock request, receiving, transfer and distribution validation.                                                |
| Billing                 | rwanda_billing.py                                                                                                   | Invoice and payment-entry relationships for the Rwanda workflow.                                               |
| Workspace               | workspace_links.py; rwanda_workspaces.py                                                                            | Workspace links for triage and queue workflows.                                                                |
| App wiring              | hooks.py                                                                                                            | Registers lifecycle hooks, document events, scripts, fixtures and setup entry points.                          |

The paths above are the principal files identified in the supplied
project record. They are not a substitute for a repository-wide
inventory. Before treating this table as exhaustive, compare it with the
active repository tree and include any additional imported modules,
Client Scripts, DocTypes, reports, workspaces and fixtures.

## 7.1 Custom fields and form behaviour

Custom fields extend standard Healthcare DocTypes rather than requiring
every standard DocType to be replaced. Client-side JavaScript controls
form layout and user interaction. Python modules implement server-side
validation, data preparation and workflow behaviour. Property Setters
adjust standard DocType properties. Hooks connect these custom
behaviours to Frappe lifecycle events.

## 7.2 Triage implementation

Triage uses one Triage Assessment as the canonical triage record. Adult,
Child, Infant and Maternity interfaces synchronise their relevant values
into the parent assessment. Scoring modules calculate TEWS and determine
the triage category. The resulting category is used by orientation and
queue logic. Vital Signs creation is controlled through the triage
workflow.

## 7.3 Consultation prefill

rwanda_vitals_prefill.py transfers triage observations into the Patient
Encounter during validation. The copied values remain editable by the
clinician. The CDS payload builder reads the encounter values, so
changes made and saved in the consultation are reflected in the
consultation request.

# 8. Hooks, DocTypes and lifecycle behaviour

hooks.py is the integration point between the Rwanda customisation
modules and Frappe. It registers setup and document lifecycle behaviour.
The documented after_migrate sequence invokes run_rwanda_setup, which
installs registration, OPD, triage, queue links and the CDS module in
that order.

| **Lifecycle point**               | **Registered behaviour**                                                          | **Effect**                                                                            |
|-----------------------------------|-----------------------------------------------------------------------------------|---------------------------------------------------------------------------------------|
| after_migrate                     | run_rwanda_setup                                                                  | Installs or updates Rwanda setup components in the defined sequence.                  |
| Patient Encounter validate        | validate_rwanda_opd_encounter; validate_rwanda_consultation; triage vital prefill | Validates OPD/consultation data and copies triage vitals into the encounter.          |
| Patient Encounter submit          | Medication dispensing creation logic                                              | Creates the dispensing record from the encounter prescription rows where configured.  |
| Queue actions                     | queue_api and queue-related handlers                                              | Creates or reopens the encounter and updates queue state.                             |
| Wildcard medical-record on_submit | Medical-record hook registered for all DocTypes                                   | Runs the common medical-record submission behaviour alongside explicit DocType hooks. |

When maintaining hooks, check the order and interaction of handlers.
Frappe may execute multiple handlers for the same event. A new handler
should not unintentionally duplicate work performed by an existing
controller override or wildcard hook.

## 8.1 DocType ownership

In the current fork, Rwanda customisations are colocated with the
Healthcare app. In the planned ncds_emr architecture, decide explicitly
whether each custom DocType remains in healthcare or is owned by
ncds_emr. A DocType's JSON, controller, permissions, fixtures and
imports must agree on its owning app. Do not move only a Python
controller while leaving inconsistent metadata or module ownership.

# 9. Clone architecture: relocation to ncds_emr

A separate clone is being used to explore extracting Rwanda-specific
customisations from the Healthcare fork into a dedicated ncds_emr app.
This is a target architecture and migration workstream; it must not be
confused with the current implementation described in Sections 4–8.

## 9.1 Target architecture

> frappe-bench/apps/  
> frappe/  
> erpnext/  
> healthcare/ \# upstream Healthcare dependency  
> ncds_emr/ \# Rwanda-specific implementation  
>   
> ncds_emr  
> depends on healthcare  
> owns Rwanda-specific Python modules and setup  
> registers document events and client-side assets  
> creates/manages Rwanda custom fields  
> references Healthcare DocTypes where they remain upstream-owned

## 9.2 Relocation principles

- Keep upstream Healthcare code unchanged wherever possible.

- Declare healthcare as a dependency of ncds_emr and install both apps
  on the site.

- Move Rwanda-specific Python modules, setup functions and app-level
  logic into ncds_emr.

- Use create_custom_fields to manage custom fields rather than relying
  on fixtures as the primary field-definition mechanism.

- Use doc_events and other supported hooks to attach behaviour to
  Healthcare DocTypes instead of directly editing upstream controllers.

- Keep existing Healthcare DocTypes in healthcare when they are standard
  upstream DocTypes. For new Rwanda-specific DocTypes, define and verify
  ownership deliberately.

- Update Python imports, hook references, Client Script installation,
  module paths and setup entry points after moving code.

- Verify event ordering and idempotency on a test site before applying
  the architecture to the main site.

## 9.3 Suggested target app structure

> ncds_emr/  
> ncds_emr/  
> \_\_init\_\_.py  
> hooks.py  
> install.py  
> setup/  
> \_\_init\_\_.py  
> custom_fields.py  
> property_setters.py  
> workspaces.py  
> registration/  
> \_\_init\_\_.py  
> rwanda_registration.py  
> triage/  
> \_\_init\_\_.py  
> setup.py  
> form_sync.py  
> scoring.py  
> tews.py  
> queue/  
> \_\_init\_\_.py  
> queue_api.py  
> queue_encounter.py  
> consultation/  
> \_\_init\_\_.py  
> rwanda_opd.py  
> rwanda_consultation.py  
> rwanda_vitals_prefill.py  
> cds/  
> \_\_init\_\_.py  
> rwanda_cds.py  
> pharmacy/  
> laboratory/  
> billing/  
> stock/

This is a proposed organisation, not a statement that these exact
directories already exist. Preserve the actual module names where
practical and document any deliberate renaming.

## 9.4 Migration sequence

6.  Create the ncds_emr app and declare its dependency on healthcare.

7.  Inventory all Rwanda-specific custom fields, Property Setters,
    Client Scripts, hooks, Python modules, DocTypes, workspaces, reports
    and fixtures in the clone.

8.  Convert field definitions into create_custom_fields declarations
    with stable fieldnames, correct DocType ownership and update
    behaviour.

9.  Move Python modules and setup functions into ncds_emr; update all
    imports and references.

10. Register server-side behaviour through ncds_emr hooks and
    doc_events. Confirm that handlers run once and in the intended
    order.

11. Move or reinstall Client Scripts and workspace definitions through
    the new app's setup mechanism.

12. Check DocType ownership, module metadata, permissions, fixtures and
    migration behaviour.

13. Run install/migrate and functional tests on the clone's test site.
    Verify registration, triage, orientation, queue, encounter, CDS,
    prescriptions, pharmacy, lab, stock and billing.

14. Only after successful verification should the new app architecture
    be considered ready for the main site.

## 9.5 Migration risks to verify

| **Risk**                                      | **Verification**                                                                                                        |
|-----------------------------------------------|-------------------------------------------------------------------------------------------------------------------------|
| Duplicate custom fields or setup side effects | Run setup more than once on a disposable site and confirm idempotency.                                                  |
| Wrong DocType ownership                       | Check module, app, JSON/controller location, permissions and installed-app metadata.                                    |
| Hook order changes                            | Trace each relevant event and confirm validation, prefill and submit handlers execute in the correct order.             |
| Broken imports                                | Search the clone for old healthcare.\* custom module paths and run import checks.                                       |
| Client Script not installed                   | Confirm scripts are installed and active after a clean site setup.                                                      |
| Fixture overwriting custom fields             | Confirm the new custom-field setup is the authoritative source and that migration does not revert values or properties. |
| Missing dependencies                          | Install ncds_emr only after healthcare is installed and confirm app dependency metadata.    

## Running on Ubuntu (native Linux)

Everything runs on one machine: Docker for the AI service, the Frappe bench for the EMR. Follow the main setup guide, with these Ubuntu-specific steps.

### 1. Install the tools

    sudo apt update
    sudo apt install -y git curl python3-dev python3-pip python3-venv redis-server \
        mariadb-server libmariadb-dev xvfb libfontconfig wkhtmltopdf

- **Docker:** install Docker Engine and the Compose plugin from the official Docker documentation for Ubuntu, then run `sudo usermod -aG docker $USER` and log out and in again.
- **Node.js 18 and Yarn:** install with nvm, then `npm install -g yarn`.
- **MariaDB:** apply the character-set settings from the official Frappe v15 installation guide, then restart MariaDB.
- **Bench:** `pipx install frappe-bench`.

### 2. AI service

    git clone <NCD-CDS-System repository URL>
    cd NCD-CDS-System
    cp .env.example .env
    sed -i 's/\r$//' .env        # remove Windows line endings if present
    nano .env                    # add your own GROQ_API_KEY

On Linux, Docker does not provide `host.docker.internal`. The repository's `docker-compose.override.yml` adds it with `extra_hosts` (`host-gateway`); keep that file.

    docker run -d --name qdrant -p 6333:6333 -p 6334:6334 -v qdrant_storage:/qdrant/storage qdrant/qdrant
    docker compose build backend
    docker compose up -d
    curl http://localhost:8001/health

### Load the Rwandan clinical guideline passages into Qdrant (run once)

From the root of the `NCD-CDS-System` repository, copy the indexing script and prepared guideline corpus into the running backend container:

```bash
docker compose cp backend/scripts/index_corpus.py backend:/tmp/index_corpus.py
docker compose cp backend/scripts/rag_corpus_semantic.json backend:/tmp/corpus.json
```

Run the indexing script:

```bash
docker compose exec backend python -c "import sys; sys.path.insert(0,'/tmp'); import index_corpus; index_corpus.main('/tmp/corpus.json','host.docker.internal')"
```

The script loads the 389 prepared guideline passages, generates their embeddings using `nomic-ai/nomic-embed-text-v1.5`, and stores the embeddings and associated metadata in the Qdrant collection `rag_corpus`.

The first run downloads the embedding model, so it may take several minutes. Wait for the indexing process to finish before proceeding.

**Expected result:** All 389 passages are successfully indexed in Qdrant.

Run this step once when setting up a new environment. Do not delete and recreate an existing Qdrant collection unless you intentionally want to replace its contents.

### 3. Frappe EMR

    cd ~
    bench init --frappe-branch version-15 frappe-bench
    cd frappe-bench
    bench get-app erpnext --branch version-15
    bench get-app https://github.com/Auda-frontend/Frappe-EMR.git --branch version-15
    bench new-site emr.localhost --admin-password <choose-a-password>
    bench --site emr.localhost install-app erpnext
    bench --site emr.localhost install-app healthcare
    bench --site emr.localhost migrate
    bench --site emr.localhost set-config rw_cds_url http://127.0.0.1:8001
    bench use emr.localhost
    bench start

Open http://emr.localhost:8000 and sign in as `Administrator`. The AI service is reached directly on `127.0.0.1:8001`; no extra network setup is needed on Ubuntu.

### Ubuntu notes

- If `docker` says permission denied, the group change needs a fresh login, or prefix the commands with `sudo`.
- Port 8000 is Frappe and 8001 is the AI service. Check what is using a port with `sudo ss -ltnp | grep :8001`.
- If the backend cannot reach Qdrant, check that the `extra_hosts` entry is present: `docker compose config | grep -A2 extra_hosts`.

# 10. Configuration and deployment

## 10.1 EMR startup and setup

> \# From the Frappe bench directory  
> bench start  
>   
> \# Run the documented Rwanda setup entry point after relevant
> changes  
> bench --site \<site\> execute
> healthcare.healthcare.rwanda_cds.install_rwanda_cds  
> bench --site \<site\> clear-cache  
> bench restart

The command above reflects the current Healthcare-fork implementation.
After relocation, the setup command and import path must be updated to
the ncds_emr entry point and documented here once verified.

## 10.2 AI service startup

> \# From a local checkout of the separate NCD-CDS-System repository

Qdrant runs as a separate container in the documented environment and
must be available. Preserve its qdrant_storage volume.

## 10.3 Important environment settings

| **Setting**           | **Purpose / handling**                                                                            |
|-----------------------|---------------------------------------------------------------------------------------------------|
| GROQ_API_KEY          | Secret API credential. Keep outside source control.                                               |
| GROQ_MODEL            | Language model identifier; documented current value is openai/gpt-oss-20b.                        |
| ENABLE_AI_EXPLANATION | Enables or disables model-generated explanations.                                                 |
| COLLECTION_NAME       | Qdrant collection name; documented value is rag_corpus.                                           |
| MIN_RAG_SCORE         | Minimum similarity score for retrieved guideline passages; documented baseline is 0.65.           |
| QDRANT_HOST           | Qdrant host as seen from the backend container; documented compose value is host.docker.internal. |
| rw_cds_url            | Frappe site setting containing the AI service base URL.                                           |
| rw_cds_api_key        | Optional Frappe site setting for Bearer-token authentication.                                     |

Never include secret values in this document, source control,
screenshots or issue reports. Rotate exposed credentials and use
environment or secret-management facilities appropriate to the
deployment.

## 10.4 Embedding model compatibility

The documented backend environment pins sentence-transformers==3.4.1 and
transformers\>=4.44,\<5 for compatibility with the Nomic embedding
model. The Dockerfile and runtime environment must remain aligned; do
not rely on an undocumented manual change inside a running container.

# 11. Testing and verification strategy

## 11.1 EMR workflow tests

| **Area**              | **Minimum verification**                                                                                                                   |
|-----------------------|--------------------------------------------------------------------------------------------------------------------------------------------|
| Registration          | Create a patient and verify required Rwanda identifiers and registration fields persist.                                                   |
| Triage                | Test Adult, Child, Infant and Maternity flows; confirm values synchronise into the single Triage Assessment and TEWS/category are correct. |
| Orientation and queue | Verify category-to-priority mapping, destination queue creation, Proceed/Open/No Show actions and encounter linkage.                       |
| Consultation          | Verify triage vitals prefill, editability, encounter validation and persistence.                                                           |
| CDS integration       | Verify request payload, service response, timeout handling, warning display and selected medicine/test insertion.                          |
| Orders and dispensing | Verify prescription rows, dispensing creation, lab orders and pharmacy processing.                                                         |
| Billing and stock     | Verify invoice links, payment links, stock request, receiving and distribution validation.                                                 |

## 11.2 Rules-engine tests

The rules-engine test procedure should exercise the actual compiled JAR,
not a separate reimplementation of the rules. The local dm_jar_tests.py
script is intended to send patient cases through the JAR inside the
backend container. It must be committed, together with any required test
data, to the NCD-CDS-System repository before this procedure can be
treated as available to other developers. Include positive, negative,
boundary and emergency cases, and record the expected clinical outcome
and the rules that fired.

> The dm_jar_tests.py script is currently used for local testing against
> the compiled rules JAR. Commit this script and its required test data
> to the NCD-CDS-System repository so other developers can run the same
> tests. Add the final command here after the repository location and
> prerequisites have been verified.

## 11.3 End-to-end CDS cases

- Hypertension case with severe blood pressure and headache.

- Diabetes case with elevated glucose and co-existing hypertension.

- Normal or non-diagnostic case to confirm that inappropriate diagnoses
  and treatment recommendations are not produced.

For each case, verify the EMR payload, backend mapping, Java runner
input, rule output, facility filter, explanation/fallback and final EMR
display. Record response time and any warnings.

## 11.4 Test-site policy

Use the ncds_emr development clone on emr-clone.localhost for relocation
and integration verification. Keep its configuration separate from the
main EMR site. Do not promote relocation or workflow changes to the main
site until the complete patient journey and CDS integration have passed
the agreed tests.

# 12. Operational constraints and known gaps

| **Area**              | **Current documented position**                                                                                                                                                                                           |
|-----------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Clinical scope        | Hypertension and diabetes are the initial supported NCDs.                                                                                                                                                                 |
| AI explanation        | Explanation generation is supported by the architecture; the backend includes fallback behaviour. Verify the deployed configuration and current reliability before describing it as fully operational.                    |
| Facility filtering    | Facility level is resolved and sent; confirm that the backend filter uses the supplied level correctly.                                                                                                                   |
| Hypertension rules    | A full clinical review across combinations of vital signs and facility levels remains required.                                                                                                                           |
| Diabetes rules        | DiabetesRules.drl is unchanged across versions. If observed staging differs, trace the EMR payload, backend field mapping and DroolsJsonRunner.java mapping. Confirm the deployed JAR matches the unchanged source rules. |
| NCD routing           | Automatic NCD classification and routing at orientation are not implemented.                                                                                                                                              |
| Follow-up             | Follow-up can be recorded, but automated reminders and overdue processing are not implemented.                                                                                                                            |
| Production deployment | Current per-health-centre site arrangement is a testing setup, not a confirmed production deployment model.                                                                                                               |
| Evaluation logging    | Structured logging of inputs, decisions, explanations, model/prompt versions, retrieved passages, timing and clinician feedback remains planned.                                                                          |

Treat this section as a maintenance checklist. Update it whenever a
feature is verified, changed or deployed. Do not turn an intended
feature into a completed capability without evidence from the running
system.

# 13. Developer change guide

| **If the change is…**                   | **Start with…**                                                          | **Then verify…**                                                                                |
|-----------------------------------------|--------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------|
| Patient registration field or behaviour | rwanda_registration.py; patient_rw_registration.js; custom field setup   | Field definition, permissions, client behaviour, save and reload.                               |
| TEWS scoring or triage category         | rwanda_triage/scoring.py; tews.py; form_sync.py                          | Clinical approval, age group mapping, boundary tests and displayed category.                    |
| Orientation priority or queue flow      | internal_orientation.py; queue_api.py; queue_encounter.py; queue_list.js | Queue entry creation, state transitions and encounter linkage.                                  |
| Consultation field or validation        | rwanda_consultation.py; rwanda_opd.py; patient encounter JS              | Validation, persistence and effect on CDS payload.                                              |
| Triage vital prefill                    | rwanda_vitals_prefill.py                                                 | Correct source mapping, editable values and no duplicate records.                               |
| CDS request or dialog                   | rwanda_cds.py                                                            | Payload schema, missing-value handling, timeout and UI response.                                |
| Clinical rule                           | HypertensionRules.drl or DiabetesRules.drl; DroolsJsonRunner.java        | Input mapping, real-JAR tests, clinical review and regression cases.                            |
| Guideline explanation or retrieval      | backend/llm_service.py; Qdrant collection and configuration              | Retrieved passage relevance, model output, fallback and explanation alignment with rule result. |
| Facility formulary                      | rwanda_facility.py; eml_formulary_filter.py                              | Facility level mapping and filtering of unavailable items.                                      |
| Pharmacy, lab, billing or stock         | Relevant rwanda\_\*.py module listed in Section 7                        | Document lifecycle, links between records and end-to-end workflow.                              |

## 13.1 Recommended change procedure

15. Identify the owning component and the source file responsible for
    the behaviour.

16. Trace callers, imports, hooks, Client Scripts and DocType fields
    before editing.

17. Update the implementation and its data contract together where
    applicable.

18. Add or update focused tests, then run the relevant integration
    tests.

19. Verify the complete user journey on the test site.

20. Update this document when file responsibilities, API contracts,
    configuration or workflow behaviour change.

## 13.2 What a future developer should inspect first

- Frappe hooks.py to understand which modules are registered and when
  they execute.

- The relevant DocType JSON and controller to understand the record
  schema and lifecycle.

- The corresponding Client Script to understand browser-side behaviour.

- The server-side Rwanda module to understand validation, data mapping
  and workflow logic.

- The AI request builder and FastAPI route to understand the
  EMR-to-backend contract.

- The Java runner and DRL files to understand how input fields become
  clinical decisions.

- The explanation service and Qdrant collection to understand how
  guideline context is retrieved and presented.

# Appendix A. Key API and configuration references

| **Reference**                   | **Value / meaning**                      |
|---------------------------------|------------------------------------------|
| CDS endpoint                    | POST /api/v1/cds/evaluate-direct         |
| EMR service URL setting         | rw_cds_url                               |
| Optional authentication setting | rw_cds_api_key (Bearer token)            |
| Documented EMR timeout          | 110 seconds                              |
| Qdrant collection               | rag_corpus                               |
| Documented Qdrant point count   | 389                                      |
| Current documented model        | openai/gpt-oss-20b                       |
| Rules files                     | HypertensionRules.drl; DiabetesRules.drl |

# Appendix B. Documentation maintenance

This guide describes the architecture and file responsibilities
supported by the supplied project documentation. For a complete
source-level handover, maintain a repository inventory containing every
custom Python module, JavaScript Client Script, DocType, report,
workspace, fixture, API route, rules file and test. Add a short entry
for each file describing its purpose, callers/importers, records or
payloads it reads and writes, and the tests that cover it.

When the ncds_emr relocation is complete, revise Sections 7–10 to show
the verified new app paths and setup entry points. Remove references to
the old fork locations only after confirming that the corresponding code
has been removed or is no longer authoritative.
