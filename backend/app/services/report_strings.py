"""Report copy in Arabic, French and English.

Kept out of `reportgen` so the layout code stays readable and translators can work on one
file. Every key exists in all three languages; `reportgen` looks strings up through
`strings(lang)`, which falls back to English for an unknown key rather than raising.

Arabic uses standard clinical terminology (the DR grades follow the Arabic
ophthalmology convention "اعتلال الشبكية السكري" with the ICDR severity qualifiers).
All Arabic strings are stored in **logical order**; shaping and bidi reordering happen at
render time in `app.services.rtl`.
"""
from __future__ import annotations

from typing import Any

LANGS = ("en", "fr", "ar")

# --- canonical label space, per language -------------------------------------------
LABEL_NAMES: dict[str, dict[str, str]] = {
    "en": {
        "normal": "No referable disease",
        "dr_mild": "Mild non-proliferative diabetic retinopathy",
        "dr_moderate": "Moderate non-proliferative diabetic retinopathy",
        "dr_severe": "Severe non-proliferative diabetic retinopathy",
        "dr_proliferative": "Proliferative diabetic retinopathy",
        "glaucoma_suspect": "Glaucoma suspect",
        "amd": "Age-related macular degeneration",
        "media_opacity": "Media opacity / ungradeable region",
        "other": "Other abnormality",
    },
    "fr": {
        "normal": "Aucune maladie à référer",
        "dr_mild": "Rétinopathie diabétique non proliférante légère",
        "dr_moderate": "Rétinopathie diabétique non proliférante modérée",
        "dr_severe": "Rétinopathie diabétique non proliférante sévère",
        "dr_proliferative": "Rétinopathie diabétique proliférante",
        "glaucoma_suspect": "Suspicion de glaucome",
        "amd": "Dégénérescence maculaire liée à l'âge",
        "media_opacity": "Opacité des milieux / zone non interprétable",
        "other": "Autre anomalie",
    },
    "ar": {
        "normal": "لا يوجد مرض يستوجب التحويل",
        "dr_mild": "اعتلال الشبكية السكري غير التكاثري الخفيف",
        "dr_moderate": "اعتلال الشبكية السكري غير التكاثري المتوسط",
        "dr_severe": "اعتلال الشبكية السكري غير التكاثري الشديد",
        "dr_proliferative": "اعتلال الشبكية السكري التكاثري",
        "glaucoma_suspect": "الاشتباه بالزرق (الجلوكوما)",
        "amd": "التنكس البقعي المرتبط بالعمر",
        "media_opacity": "عتامة في وسائط العين — منطقة غير قابلة للتقييم",
        "other": "خلل آخر في الشبكية",
    },
}

# --- plain-language explanation for the patient report ------------------------------
PLAIN_MEANING: dict[str, dict[str, str]] = {
    "en": {
        "normal": (
            "The photograph of the back of your eye did not show signs of disease that "
            "need treatment right now. Keep screening on schedule so any change is "
            "caught early."
        ),
        "dr_mild": (
            "There are very early changes in the small blood vessels of your retina, "
            "caused by diabetes. Nothing needs treatment now, but it means your eyes "
            "should be photographed again on schedule."
        ),
        "dr_moderate": (
            "Diabetes has started to affect the small blood vessels of your retina more "
            "clearly. This does not usually affect your sight yet, but an eye specialist "
            "should look at it."
        ),
        "dr_severe": (
            "Diabetes has caused significant changes in the blood vessels of your "
            "retina. Left untreated this can threaten your sight, and treatment works "
            "well when it starts early."
        ),
        "dr_proliferative": (
            "New, fragile blood vessels are growing in your retina — the advanced stage "
            "of diabetic eye disease. This can cause sudden sight loss, and treatment "
            "should start quickly."
        ),
        "glaucoma_suspect": (
            "The optic nerve in this photograph has a shape that can be an early sign of "
            "glaucoma. This is not a diagnosis: it needs specific tests, including an eye "
            "pressure check and a visual field test."
        ),
        "amd": (
            "There are changes at the centre of your retina (the macula) of the kind seen "
            "in age-related macular degeneration. A specialist should examine it, because "
            "early treatment protects central vision."
        ),
        "media_opacity": (
            "The photograph was not clear enough to read reliably — often because of a "
            "cataract, a small pupil, or a reflection. We need to take another picture."
        ),
        "other": (
            "The photograph shows a change that is not part of the routine screening "
            "list. An eye specialist should take a closer look."
        ),
    },
    "fr": {
        "normal": (
            "La photographie du fond de votre œil ne montre pas de signe de maladie "
            "nécessitant un traitement immédiat. Poursuivez le dépistage aux dates "
            "prévues afin de détecter tôt tout changement."
        ),
        "dr_mild": (
            "On observe des modifications très précoces des petits vaisseaux de votre "
            "rétine, liées au diabète. Aucun traitement n'est nécessaire aujourd'hui, "
            "mais un nouveau contrôle photographique est important."
        ),
        "dr_moderate": (
            "Le diabète commence à toucher plus nettement les petits vaisseaux de votre "
            "rétine. Votre vision n'est en général pas encore affectée, mais un "
            "ophtalmologiste doit examiner ces images."
        ),
        "dr_severe": (
            "Le diabète a provoqué des modifications importantes des vaisseaux de votre "
            "rétine. Sans traitement, votre vision peut être menacée ; le traitement est "
            "très efficace lorsqu'il commence tôt."
        ),
        "dr_proliferative": (
            "De nouveaux vaisseaux fragiles se développent dans votre rétine : c'est le "
            "stade avancé de la maladie diabétique de l'œil. Une perte de vue brutale est "
            "possible et le traitement doit commencer rapidement."
        ),
        "glaucoma_suspect": (
            "Le nerf optique visible sur cette photographie a un aspect qui peut être un "
            "signe précoce de glaucome. Ce n'est pas un diagnostic : des examens "
            "spécifiques sont nécessaires (tension oculaire, champ visuel)."
        ),
        "amd": (
            "Le centre de votre rétine (la macula) présente des modifications du type "
            "observé dans la dégénérescence maculaire liée à l'âge. Un spécialiste doit "
            "l'examiner, car un traitement précoce protège la vision centrale."
        ),
        "media_opacity": (
            "La photographie n'était pas suffisamment nette pour être interprétée — "
            "souvent à cause d'une cataracte, d'une pupille étroite ou d'un reflet. Une "
            "nouvelle image est nécessaire."
        ),
        "other": (
            "La photographie montre une anomalie qui ne fait pas partie de la liste de "
            "dépistage habituelle. Un ophtalmologiste doit l'examiner de plus près."
        ),
    },
    "ar": {
        "normal": (
            "لم تُظهر صورة قاع العين علامات مرض يحتاج إلى علاج في الوقت الحالي. "
            "يُنصح بمتابعة الفحص في المواعيد المقررة حتى يُكتشف أي تغيّر مبكراً."
        ),
        "dr_mild": (
            "توجد تغيّرات مبكرة جداً في الأوعية الدموية الدقيقة في شبكية العين نتيجة "
            "مرض السكري. لا حاجة إلى علاج الآن، لكن من المهم إعادة تصوير العين في "
            "الموعد المحدد."
        ),
        "dr_moderate": (
            "بدأ السكري يؤثر بشكل أوضح في الأوعية الدموية الدقيقة في شبكية العين. "
            "لا يتأثر النظر عادةً في هذه المرحلة، لكن يجب أن يفحص طبيب العيون هذه الصور."
        ),
        "dr_severe": (
            "أدى السكري إلى تغيّرات كبيرة في أوعية شبكية العين. قد يهدد ذلك النظر إذا "
            "لم يُعالج، والعلاج فعّال جداً عند البدء به مبكراً."
        ),
        "dr_proliferative": (
            "تنمو أوعية دموية جديدة وهشّة في شبكية العين، وهي المرحلة المتقدمة من "
            "اعتلال الشبكية السكري. يمكن أن يحدث فقدان مفاجئ للنظر، ويجب البدء بالعلاج "
            "بسرعة."
        ),
        "glaucoma_suspect": (
            "شكل العصب البصري في هذه الصورة قد يكون علامة مبكرة على الزرق (الجلوكوما). "
            "هذا ليس تشخيصاً: يحتاج إلى فحوصات خاصة تشمل قياس ضغط العين وفحص مجال الرؤية."
        ),
        "amd": (
            "توجد تغيّرات في مركز الشبكية (البقعة الصفراء) من النوع الذي يُرى في التنكس "
            "البقعي المرتبط بالعمر. يجب أن يفحصها طبيب مختص، لأن العلاج المبكر يحمي "
            "الرؤية المركزية."
        ),
        "media_opacity": (
            "لم تكن الصورة واضحة بما يكفي لقراءتها بشكل موثوق، وغالباً يكون السبب "
            "الساد (الكاتاراكت) أو ضيق حدقة العين أو انعكاس الضوء. نحتاج إلى صورة جديدة."
        ),
        "other": (
            "تُظهر الصورة تغيّراً لا يدخل في قائمة الفحص الروتيني. يُنصح بأن يفحصه "
            "طبيب عيون بشكل أدق."
        ),
    },
}

STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # --- headings & meta ---
        "title": "AI Retinal Screening Report",
        "patient_title": "Your Eye Screening Result",
        "patient": "Patient",
        "dob": "Date of birth",
        "sex": "Sex",
        "eye": "Eye",
        "modality": "Modality",
        "study_date": "Study date",
        "report_date": "Report generated",
        "diabetic": "Diabetic",
        "yes": "Yes",
        "no": "No",
        "images": "Submitted images",
        "retinal_image": "Your retinal photograph",
        "license_number": "Licence no.",
        # --- clinical sections ---
        "model_results": "Model council results",
        "model": "Model",
        "version": "Version",
        "finding": "Top finding",
        "confidence": "Confidence",
        "consensus": "Consensus",
        "verdict": "Verdict",
        "agreement": "Agreement score",
        "urgency": "Urgency",
        "referable": "Referable",
        "recommendation": "Recommendation",
        "quality": "Image quality",
        "gradeable": "Gradeable",
        "quality_score": "Quality score",
        "quality_issues": "Issues",
        "review": "Doctor review",
        "review_pending": "Pending doctor review",
        "review_confirmed": "AI finding confirmed by {name} on {date}",
        "review_overridden": "AI finding overridden by {name} on {date} — final label: {label}",
        "review_notes": "Reviewer notes",
        "signed_by": "Reviewed and signed by",
        "licensing": "Model licensing",
        "licence_class": "Licence",
        "licence_terms": "Licence terms",
        "research_mode_notice": (
            "Research mode: at least one council member runs on weights that are not "
            "licensed for commercial clinical use, or on a stub adapter. This report is "
            "for development and research only."
        ),
        # --- urgency / verdict ---
        "urgency_routine": "ROUTINE",
        "urgency_soon": "SOON",
        "urgency_urgent": "URGENT",
        "urgency_abstain": "UNGRADEABLE",
        "verdict_unanimous": "Unanimous",
        "verdict_majority": "Majority",
        "verdict_split": "Split",
        "verdict_abstain": "Abstain",
        # --- traffic light (patient report) ---
        "light_routine": "NO URGENT PROBLEM FOUND",
        "light_soon": "NEEDS A SPECIALIST VISIT SOON",
        "light_urgent": "NEEDS URGENT ATTENTION",
        "light_abstain": "WE NEED TO TAKE ANOTHER PHOTOGRAPH",
        "what_it_means": "What this means",
        "what_to_do": "What to do next",
        "your_next_visit": "Your next check-up",
        "questions": "Questions? Contact the clinic on the number above.",
        "do_routine": (
            "No urgent action is needed. Keep your appointment for the next screening "
            "below, and come back sooner if your sight changes."
        ),
        "do_soon": (
            "Book an appointment with an eye specialist for the date below. Bring this "
            "sheet with you. Do not wait for symptoms — early treatment works best."
        ),
        "do_urgent": (
            "Contact the clinic now to be seen by an eye specialist as soon as "
            "possible. Bring this sheet with you to the appointment."
        ),
        "do_abstain": (
            "We could not read this photograph reliably. Please come back so we can "
            "take another picture — nothing is wrong with your eye because of this."
        ),
        # --- recall ---
        "recall": "Follow-up",
        "recall_due": "Due",
        "recall_interval": "Interval",
        "recall_action": "Action",
        "recall_reason": "Based on",
        "recall_convention": (
            "Follow-up intervals are a Basira clinical-workflow convention for screening "
            "recall, not a medical guideline; the treating physician sets the final date."
        ),
        "interval_2_weeks": "2 weeks",
        "interval_1_month": "1 month",
        "interval_3_months": "3 months",
        "interval_6_months": "6 months",
        "interval_12_months": "12 months",
        "interval_24_months": "24 months",
        "recall_action_urgent_referral": "Urgent referral to an ophthalmologist",
        "recall_action_ophthalmology_review": "Ophthalmology review",
        "recall_action_specialist_opinion": "Specialist opinion",
        "recall_action_rescreen": "Routine rescreening",
        "recall_action_retake": "Retake the photograph",
        # --- compliance ---
        "disclaimer": "AI decision support — not a substitute for clinical judgment",
        "consent_default": (
            "Processed by the clinic as data controller under Lebanese Law 81/2018 "
            "art. 91 (medical-diagnosis basis) with the patient's explicit consent."
        ),
        "stub_notice": (
            "Generated in stub mode with mock model adapters — not for clinical use."
        ),
    },
    "fr": {
        "title": "Rapport de dépistage rétinien par IA",
        "patient_title": "Résultat de votre dépistage oculaire",
        "patient": "Patient",
        "dob": "Date de naissance",
        "sex": "Sexe",
        "eye": "Œil",
        "modality": "Modalité",
        "study_date": "Date de l'examen",
        "report_date": "Rapport généré le",
        "diabetic": "Diabétique",
        "yes": "Oui",
        "no": "Non",
        "images": "Images soumises",
        "retinal_image": "Votre photographie rétinienne",
        "license_number": "N° d'agrément",
        "model_results": "Résultats du conseil de modèles",
        "model": "Modèle",
        "version": "Version",
        "finding": "Résultat principal",
        "confidence": "Confiance",
        "consensus": "Consensus",
        "verdict": "Verdict",
        "agreement": "Score d'accord",
        "urgency": "Urgence",
        "referable": "À référer",
        "recommendation": "Recommandation",
        "quality": "Qualité de l'image",
        "gradeable": "Interprétable",
        "quality_score": "Score de qualité",
        "quality_issues": "Problèmes",
        "review": "Revue médicale",
        "review_pending": "En attente de revue par le médecin",
        "review_confirmed": "Résultat IA confirmé par {name} le {date}",
        "review_overridden": "Résultat IA modifié par {name} le {date} — diagnostic final : {label}",
        "review_notes": "Notes du médecin",
        "signed_by": "Revu et signé par",
        "licensing": "Licences des modèles",
        "licence_class": "Licence",
        "licence_terms": "Termes de la licence",
        "research_mode_notice": (
            "Mode recherche : au moins un membre du conseil utilise des poids non "
            "licenciés pour un usage clinique commercial, ou un adaptateur simulé. Ce "
            "rapport est réservé au développement et à la recherche."
        ),
        "urgency_routine": "ROUTINE",
        "urgency_soon": "PROCHAINEMENT",
        "urgency_urgent": "URGENT",
        "urgency_abstain": "NON INTERPRÉTABLE",
        "verdict_unanimous": "Unanime",
        "verdict_majority": "Majoritaire",
        "verdict_split": "Partagé",
        "verdict_abstain": "Abstention",
        "light_routine": "AUCUN PROBLÈME URGENT DÉTECTÉ",
        "light_soon": "CONSULTATION SPÉCIALISÉE À PRÉVOIR",
        "light_urgent": "PRISE EN CHARGE URGENTE NÉCESSAIRE",
        "light_abstain": "UNE NOUVELLE PHOTOGRAPHIE EST NÉCESSAIRE",
        "what_it_means": "Ce que cela signifie",
        "what_to_do": "Ce qu'il faut faire",
        "your_next_visit": "Votre prochain contrôle",
        "questions": "Des questions ? Contactez la clinique au numéro ci-dessus.",
        "do_routine": (
            "Aucune action urgente n'est nécessaire. Respectez la date du prochain "
            "dépistage ci-dessous, et revenez plus tôt si votre vision change."
        ),
        "do_soon": (
            "Prenez rendez-vous chez un ophtalmologiste pour la date indiquée "
            "ci-dessous. Apportez cette feuille. N'attendez pas l'apparition de "
            "symptômes : un traitement précoce est le plus efficace."
        ),
        "do_urgent": (
            "Contactez la clinique dès maintenant afin d'être vu par un "
            "ophtalmologiste au plus vite. Apportez cette feuille au rendez-vous."
        ),
        "do_abstain": (
            "Cette photographie n'a pas pu être interprétée de façon fiable. Merci de "
            "revenir pour une nouvelle image — cela ne signifie pas que votre œil a un "
            "problème."
        ),
        "recall": "Suivi",
        "recall_due": "Échéance",
        "recall_interval": "Intervalle",
        "recall_action": "Action",
        "recall_reason": "Fondé sur",
        "recall_convention": (
            "Les intervalles de suivi sont une convention de flux de travail Basira pour "
            "le rappel de dépistage, et non une recommandation médicale ; le médecin "
            "traitant fixe la date définitive."
        ),
        "interval_2_weeks": "2 semaines",
        "interval_1_month": "1 mois",
        "interval_3_months": "3 mois",
        "interval_6_months": "6 mois",
        "interval_12_months": "12 mois",
        "interval_24_months": "24 mois",
        "recall_action_urgent_referral": "Référence urgente à un ophtalmologiste",
        "recall_action_ophthalmology_review": "Contrôle ophtalmologique",
        "recall_action_specialist_opinion": "Avis spécialisé",
        "recall_action_rescreen": "Nouveau dépistage de routine",
        "recall_action_retake": "Reprendre la photographie",
        "disclaimer": "Aide à la décision par IA — ne remplace pas le jugement clinique",
        "consent_default": (
            "Traitement effectué par la clinique, responsable du traitement, au titre de "
            "l'art. 91 de la loi libanaise 81/2018 (finalité de diagnostic médical) avec "
            "le consentement explicite du patient."
        ),
        "stub_notice": (
            "Généré en mode démonstration avec des modèles simulés — usage clinique interdit."
        ),
    },
    "ar": {
        "title": "تقرير فحص شبكية العين بالذكاء الاصطناعي",
        "patient_title": "نتيجة فحص عينك",
        "patient": "المريض",
        "dob": "تاريخ الميلاد",
        "sex": "الجنس",
        "eye": "العين",
        "modality": "نوع التصوير",
        "study_date": "تاريخ الفحص",
        "report_date": "تاريخ إصدار التقرير",
        "diabetic": "مريض سكري",
        "yes": "نعم",
        "no": "لا",
        "images": "الصور المرسلة",
        "retinal_image": "صورة شبكية عينك",
        "license_number": "رقم الترخيص",
        "model_results": "نتائج مجلس النماذج",
        "model": "النموذج",
        "version": "الإصدار",
        "finding": "النتيجة الأبرز",
        "confidence": "درجة الثقة",
        "consensus": "الرأي المشترك",
        "verdict": "الحكم",
        "agreement": "درجة التوافق",
        "urgency": "درجة الاستعجال",
        "referable": "يستوجب التحويل",
        "recommendation": "التوصية",
        "quality": "جودة الصورة",
        "gradeable": "قابلة للتقييم",
        "quality_score": "درجة الجودة",
        "quality_issues": "الملاحظات",
        "review": "مراجعة الطبيب",
        "review_pending": "في انتظار مراجعة الطبيب",
        "review_confirmed": "أكّد الطبيب {name} نتيجة الذكاء الاصطناعي بتاريخ {date}",
        "review_overridden": "عدّل الطبيب {name} نتيجة الذكاء الاصطناعي بتاريخ {date} — التشخيص النهائي: {label}",
        "review_notes": "ملاحظات الطبيب",
        "signed_by": "روجع ووقّع من قبل",
        "licensing": "تراخيص النماذج",
        "licence_class": "الترخيص",
        "licence_terms": "شروط الترخيص",
        "research_mode_notice": (
            "وضع البحث: يعمل عضو واحد على الأقل من مجلس النماذج بأوزان غير مرخّصة "
            "للاستخدام السريري التجاري أو بمحوّل تجريبي. هذا التقرير مخصص للتطوير "
            "والبحث فقط."
        ),
        "urgency_routine": "روتيني",
        "urgency_soon": "قريباً",
        "urgency_urgent": "عاجل",
        "urgency_abstain": "غير قابل للتقييم",
        "verdict_unanimous": "بالإجماع",
        "verdict_majority": "بالأغلبية",
        "verdict_split": "منقسم",
        "verdict_abstain": "امتناع",
        "light_routine": "لم تُكتشف مشكلة عاجلة",
        "light_soon": "يلزم زيارة طبيب مختص قريباً",
        "light_urgent": "يلزم تدخل عاجل",
        "light_abstain": "نحتاج إلى صورة جديدة",
        "what_it_means": "ماذا يعني هذا",
        "what_to_do": "ما الخطوة التالية",
        "your_next_visit": "موعد المراجعة القادم",
        "questions": "لأي استفسار، تواصل مع العيادة على الرقم أعلاه.",
        "do_routine": (
            "لا حاجة إلى أي إجراء عاجل. التزم بموعد الفحص القادم المذكور أدناه، "
            "وراجع العيادة قبل ذلك إذا طرأ أي تغيّر على نظرك."
        ),
        "do_soon": (
            "احجز موعداً عند طبيب عيون مختص في التاريخ المذكور أدناه، واصطحب هذه "
            "الورقة معك. لا تنتظر ظهور الأعراض، فالعلاج المبكر هو الأنجح."
        ),
        "do_urgent": (
            "تواصل مع العيادة الآن لتحديد موعد عاجل عند طبيب عيون مختص في أقرب وقت "
            "ممكن، واصطحب هذه الورقة معك إلى الموعد."
        ),
        "do_abstain": (
            "لم نتمكن من قراءة هذه الصورة بشكل موثوق. يرجى العودة إلى العيادة "
            "لالتقاط صورة جديدة، وهذا لا يعني وجود مشكلة في عينك."
        ),
        "recall": "المتابعة",
        "recall_due": "الموعد",
        "recall_interval": "المدة",
        "recall_action": "الإجراء",
        "recall_reason": "بناءً على",
        "recall_convention": (
            "مدد المتابعة هي عرف تنظيمي معتمد في بصيرة لجدولة استدعاء الفحص، وليست "
            "دليلاً طبياً؛ الطبيب المعالج هو من يحدد الموعد النهائي."
        ),
        "interval_2_weeks": "أسبوعان",
        "interval_1_month": "شهر واحد",
        "interval_3_months": "ثلاثة أشهر",
        "interval_6_months": "ستة أشهر",
        "interval_12_months": "اثنا عشر شهراً",
        "interval_24_months": "أربعة وعشرون شهراً",
        "recall_action_urgent_referral": "تحويل عاجل إلى طبيب عيون",
        "recall_action_ophthalmology_review": "مراجعة عند طبيب العيون",
        "recall_action_specialist_opinion": "رأي طبيب مختص",
        "recall_action_rescreen": "إعادة الفحص الروتيني",
        "recall_action_retake": "إعادة تصوير العين",
        "disclaimer": "دعم قرار بالذكاء الاصطناعي — لا يغني عن الحكم الطبي",
        "consent_default": (
            "تُعالج البيانات من قبل العيادة بصفتها المسؤولة عن المعالجة وفق المادة 91 "
            "من القانون اللبناني 81/2018 (أساس التشخيص الطبي) وبموافقة صريحة من المريض."
        ),
        "stub_notice": (
            "أُنتج هذا التقرير في وضع العرض التجريبي باستخدام نماذج محاكاة — "
            "غير مخصص للاستخدام السريري."
        ),
    },
}


class Strings:
    """Language-scoped lookup that falls back to English for missing keys."""

    __slots__ = ("lang", "_table", "_fallback")

    def __init__(self, lang: str) -> None:
        self.lang = lang if lang in STRINGS else "en"
        self._table = STRINGS[self.lang]
        self._fallback = STRINGS["en"]

    def __getitem__(self, key: str) -> str:
        return self._table.get(key) or self._fallback.get(key, key)

    def get(self, key: str, default: Any = None) -> Any:
        value = self._table.get(key) or self._fallback.get(key)
        return value if value is not None else default

    def label(self, label: str | None) -> str:
        if not label:
            return "—"
        table = LABEL_NAMES.get(self.lang, LABEL_NAMES["en"])
        return table.get(label) or LABEL_NAMES["en"].get(label, label)

    def meaning(self, label: str | None) -> str:
        table = PLAIN_MEANING.get(self.lang, PLAIN_MEANING["en"])
        key = label or "media_opacity"
        return table.get(key) or PLAIN_MEANING["en"].get(key, "")


def strings(lang: str) -> Strings:
    return Strings(lang)
