# RWE: prepared ARPv2 run against the ARPv1 reference

Run `extraction_ab475b6f3b99`, template `transition_plan_indicators`, RWE annual report 2025. Reference: ARPv1
`docs/RWE-transition-plan-answers-2025.csv` (copied here as `RWE-transition-plan-answers-2025-v1.csv`).
The v2 values were extracted with Claude in a cloud prep session (no Gemini key there); a bank run with Gemini
can differ.

**Same answer on 60 of 64 indicators.** A difference is not automatically a v2 error: both are
model readings of the same report, and the reviewer decides.

| # | Indicator | Walk/talk | v1 | v1 page | v2 | v2 page | |
|---|---|---|---|---|---|---|---|
| 1 | A_headline_1 | talk | YES | p. 110 | YES | p. 110 | same |
| 2 | A_headline_2 | talk | YES | p. 112 | YES | p. 112 | same |
| 3 | A_ambition_3 | talk | YES | p. 110 | YES | p. 110 | same |
| 4 | A_ambition_4 | talk | YES | p. 110 | YES | p. 110 | same |
| 5 | A_ambition_5 | talk | NO | p. 110 | NO | p. 110 | same |
| 6 | A_coverage_6 | talk | NO | p. 110 | NO | p. 114 | same |
| 7 | A_coverage_7 | talk | NO | p. 110 | NO | p. 114 | same |
| 8 | A_coverage_8 | talk | YES | p. 110 | YES | p. 110 | same |
| 9 | A_pathway_11 | talk | YES | p. 110 | YES | p. 110 | same |
| 10 | A_pathway_12 | talk | YES | p. 110 | YES | p. 110 | same |
| 11 | A_offsetting_13 | talk | YES | p. 110 | YES | p. 110 | same |
| 12 | A_offsetting_14 | talk | NO | p. 110 | NO | p. 110 | same |
| 13 | A_structure_15 | talk | YES | p. 90 | YES | p. 106 | same |
| 14 | A_skills_17 | talk | YES | p. 91 | YES | p. 91 | same |
| 15 | A_skills_18 | talk | — | p. — | — | p. — | same |
| 16 | A_skills_19 | talk | — | p. — | NO | p. 143 | **differs** |
| 17 | A_accountability_21 | talk | YES | p. 107 | YES | p. 106 | same |
| 18 | A_accountability_22 | walk | NO | p. 12 | NO | p. 92 | same |
| 19 | A_incentives_26 | walk | NO | p. 92 | NO | p. 92 | same |
| 20 | A_transparency_29 | talk | YES | p. 110 | YES | p. 110 | same |
| 21 | A_transparency_30 | talk | NO | p. 73 | NO | p. 73 | same |
| 22 | A_management_32 | walk | NO | p. 106 | NO | p. 105 | same |
| 23 | A_management_33 | talk | YES | p. 109 | YES | p. 110 | same |
| 24 | A_management_34 | talk | NO | p. 86 | NO | p. 86 | same |
| 25 | A_management_35 | talk | YES | p. 106 | YES | p. 200 | same |
| 26 | A_production_39 | walk | YES | p. 7 | YES | p. 42 | same |
| 27 | A_production_40 | walk | YES | p. 107 | YES | p. 107 | same |
| 28 | A_planning_41 | walk | — | p. — | NO | p. 99 | **differs** |
| 29 | A_planning_42 | walk | YES | p. 107 | YES | p. 103 | same |
| 30 | A_planning_43 | walk | NO | p. 72 | NO | p. 100 | same |
| 31 | A_planning_44 | walk | NO | p. — | NO | p. — | same |
| 32 | A_engagement_45 | talk | NO | p. 78 | NO | p. 79 | same |
| 33 | A_engagement_46 | talk | NO | p. 109 | NO | p. 109 | same |
| 34 | A_engagement_47 | walk | NO | p. 107 | NO | p. 107 | same |
| 35 | A_engagement_48 | walk | NO | p. 107 | NO | p. 107 | same |
| 36 | A_engagement_49 | walk | NO | p. 107 | NO | p. 79 | same |
| 37 | A_fossil fuels_50 | walk | NO | p. 24 | NO | p. 108 | same |
| 38 | A_fossil fuels_51 | walk | NO | p. 108 | NO | p. 77 | same |
| 39 | A_fossil fuels_52 | walk | NO | p. 81 | NO | p. 108 | same |
| 40 | A_just transition_53 | talk | YES | p. 143 | NO | p. 140 | **differs** |
| 41 | A_just transition_54 | talk | NO | p. 140 | NO | p. 140 | same |
| 42 | A_biosphere_55 | walk | YES | p. 122 | YES | p. 122 | same |
| 43 | A_biosphere_56 | walk | NO | p. 122 | NO | p. 122 | same |
| 44 | A_biosphere_57 | walk | YES | p. 127 | YES | p. 127 | same |
| 45 | A_biosphere_58 | walk | NO | p. 89 | NO | p. 89 | same |
| 46 | A_emissions_59 | walk | YES | p. 116 | YES | p. 114 | same |
| 47 | A_emissions_60 | walk | YES | p. 116 | YES | p. 116 | same |
| 48 | A_emissions_61 | walk | YES | p. 114 | YES | p. 114 | same |
| 49 | A_emissions_62 | talk | NO | p. 118 | YES | p. 114 | **differs** |
| 50 | A_progress_66 | walk | YES | p. 111 | YES | p. 111 | same |
| 51 | A_progress_67 | walk | NO | p. 114 | NO | p. 116 | same |
| 52 | A_progress_68 | walk | NO | p. 116 | NO | p. 114 | same |
| 53 | A_progress_69 | walk | NO | p. 114 | NO | p. 114 | same |
| 54 | A_progress_70 | walk | NO | p. 116 | NO | p. 116 | same |
| 55 | A_progress_71 | walk | NO | p. 116 | NO | p. 116 | same |
| 56 | A_progress_72 | walk | NO | p. 116 | NO | p. 115 | same |
| 57 | A_progress_73 | talk | YES | p. 115 | YES | p. 115 | same |
| 58 | A_progress_74 | walk | — | p. — | — | p. — | same |
| 59 | A_capex_75 | walk | YES | p. 107 | YES | p. 103 | same |
| 60 | A_capex_77 | walk | YES | p. 102 | YES | p. 107 | same |
| 61 | A_revenues_81 | walk | YES | p. — | YES | p. 100 | same |
| 62 | A_revenues_83 | walk | YES | p. 44 | YES | p. 78 | same |
| 63 | A_engagement_86 | talk | NO | p. 107 | NO | p. 107 | same |
| 64 | A_engagement_87 | talk | — | p. — | — | p. — | same |
