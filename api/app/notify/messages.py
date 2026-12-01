"""What each notification says, in English and Telugu (DECISIONS.md D-059).

Every message names the incident, the asset and its area, says plainly what changed, and links
to the desk. It never names an owner or claimant, never says whether a change is lawful, and
never tells anyone what action to take on the ground: the official reviews the images and the
admin decides. Telugu strings are drafts for review by a native speaker.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.config import settings
from app.services.alert_view import CHANGE_LABEL, ZONE_LABEL

CHANGE_TE = {
    "building": "నిర్మాణం",
    "small_structure": "నిర్మాణం (చిన్న కట్టడం)",
    "soil_fill": "మట్టి నింపడం",
    "levelling": "నేల చదును చేయడం",
    "clearing": "చెట్లు తొలగించడం",
    "water_loss": "నీరు తగ్గడం",
    "other": "ఇతర మార్పు",
}
ZONE_TE = {
    "inside_ftl": "హద్దు లోపల",
    "buffer": "బఫర్ జోన్‌లో",
    "watch_ring": "100 మీ. పరిశీలన వలయంలో",
    "outside": "పరిశీలన పరిధి బయట",
}
DECISION = {
    "en": {"CONFIRMED": "confirmed as a real change", "DISMISSED": "dismissed as not a real change"},
    "te": {"CONFIRMED": "నిజమైన మార్పుగా నిర్ధారించబడింది", "DISMISSED": "నిజమైన మార్పు కాదని తోసిపుచ్చబడింది"},
}

TEXT = {
    "en": {
        "incident_opened.subject": "New incident {code}: {change} at {asset}",
        "incident_opened.body": "{summary}.\n\nAsset: {asset}, {area}.\nIncident {code}, opened {opened}.\n{flags}"
                                "Please look at the images, record your review and acknowledge this message:\n{link}",
        "incident_opened.unrouted": "No district officer covers this area yet. Set one on the Officials page.\n",
        "incident_decided.subject": "Incident {code} {decision}: {asset}",
        "incident_decided.body": "The senior official has {decision} incident {code} at {asset}, {area}.\n{summary}.\n\nTheir note: {note}\n{link}",
        "incident_assigned.subject": "Field visit: incident {code} at {asset}",
        "incident_assigned.body": "{by} has assigned you a field visit for incident {code} at {asset}, {area}.\n{summary}.\n\n"
                                  "Their note: {note}\n\nVisit the place, record what you find with photos and GPS, and submit your field report:\n{link}",
        "field_reported.subject": "Field report in: incident {code} at {asset}",
        "field_reported.body": "{by} has submitted a field report for incident {code} at {asset}, {area}: {outcome}.\n\n"
                               "Findings: {note}\n\nPlease review it, then recommend a decision or return it for another visit:\n{link}",
        "recommended.subject": "For your approval: incident {code} at {asset}",
        "recommended.body": "{by} recommends that incident {code} at {asset}, {area} be {recommendation}.\n{summary}.\n\n"
                            "Their note: {note}\n\nPlease approve it, or return it to the district officer:\n{link}",
        "returned.subject": "Returned to you: incident {code} at {asset}",
        "returned.field_report": "{by} has returned your field report on incident {code} at {asset}, {area}.\n\nTheir note: {note}\n\n"
                                 "Please visit again or add the evidence asked for, and submit the report again:\n{link}",
        "returned.recommendation": "{by} has returned your recommendation on incident {code} at {asset}, {area}.\n\nTheir note: {note}\n{link}",
        "outcome.confirmed": "the change is there on the ground",
        "outcome.false_alarm": "no change on the ground",
        "outcome.cannot_access": "the place could not be reached",
        "recommendation.confirm": "confirmed as a real change",
        "recommendation.dismiss": "dismissed as not a real change",
        "reminder.subject": "Reminder: incident {code} at {asset} is waiting for you",
        "reminder.body": "You were notified on {notified} and have not acknowledged it yet.\n\n{summary}.\nAsset: {asset}, {area}.\n{link}",
        "not_acknowledged.subject": "{official} has not acknowledged incident {code}",
        "not_acknowledged.body": "{official} was notified on {notified} about incident {code} at {asset}, {area}, "
                                 "and has not acknowledged it within 48 hours.\n\n{summary}.\n{link}",
        "flag.court": "A court case is recorded on this asset: the legal team should see it before anyone acts.\n",
        "flag.boundary": "The boundary is not confirmed: treat the zone as an estimate.\n",
        "flag.citizen": "Reported by a citizen ({channel}), reference {ref}. Their words and photos are on the incident page.\n",
        "satellite_review.subject": "Satellite review of incident {code} at {asset}: {result}",
        "satellite_review.body": "{summary}.\n\nAsset: {asset}, {area}.\nThe before and after images are on the incident page:\n{link}",
        "image_series.subject": "Satellite images ready for incident {code} at {asset}: {n} picture(s), {start} to {end}",
        "image_series.body": "{n} picture(s) of the place, {start} to {end}, are ready to compare.\n{detail}\n\nAsset: {asset}, {area}.\nOpen the incident page:\n{link}",
        "image_series.failed_subject": "Satellite images for incident {code} at {asset} could not be fetched",
        "review.change_found": "a change is visible",
        "review.no_change": "no change visible yet",
        "review.no_clear_look": "no clear image yet",
        "review.failed": "could not be done",
        "area.none": "area not recorded",
        "weekly_digest.subject": "Week {week}: change at {changed} assets, {new} new incidents, {waiting} waiting for you",
        "digest.scope": "Week {week} ({dates}), {scope}.",
        "digest.scope_all": "all areas",
        "digest.scope_areas": "your area: {areas}",
        "digest.watched": "{watched} locations watched: {clear} seen clearly, {no_clear} without a clear look.",
        "digest.no_clear": "No clear look this week: {names}.",
        "digest.changes": "Changes found this week:",
        "digest.change": "- {asset}: {change} of about {area_sq_m:,.0f} sq m, incident {code}{continues}",
        "digest.continues": " (seen again)",
        "digest.no_changes": "No change found this week where the look was clear.",
        "digest.new": "New incidents this week: {count}.",
        "digest.waiting_viewer": "Waiting for your review: {count}.",
        "digest.waiting_admin": "Waiting for your approval: {count}.",
        "digest.waiting_item": "- {code} at {asset}, open {days} days",
        "digest.old": "Open for more than 14 days: {count}.",
        "digest.link": "Open the desk: {link}",
    },
    "te": {
        "incident_opened.subject": "కొత్త సంఘటన {code}: {asset} వద్ద {change}",
        "incident_opened.body": "{summary}.\n\nఆస్తి: {asset}, {area}.\nసంఘటన {code}, {opened} న తెరవబడింది.\n{flags}"
                                "దయచేసి చిత్రాలను చూసి, మీ పరిశీలనను నమోదు చేసి, ఈ సందేశం అందినట్లు నిర్ధారించండి:\n{link}",
        "incident_opened.unrouted": "ఈ ప్రాంతానికి ఇంకా జిల్లా అధికారి లేరు. అధికారుల పేజీలో ఒకరిని నియమించండి.\n",
        "incident_decided.subject": "సంఘటన {code} {decision}: {asset}",
        "incident_decided.body": "{asset}, {area} వద్ద సంఘటన {code} {decision}.\n{summary}.\n\nసీనియర్ అధికారి గమనిక: {note}\n{link}",
        "incident_assigned.subject": "క్షేత్ర సందర్శన: {asset} వద్ద సంఘటన {code}",
        "incident_assigned.body": "{asset}, {area} వద్ద సంఘటన {code} కోసం {by} మీకు క్షేత్ర సందర్శన అప్పగించారు.\n{summary}.\n\n"
                                  "వారి గమనిక: {note}\n\nప్రదేశాన్ని సందర్శించి, ఫోటోలు, GPS తో మీరు చూసినది నమోదు చేసి, క్షేత్ర నివేదిక సమర్పించండి:\n{link}",
        "field_reported.subject": "క్షేత్ర నివేదిక అందింది: {asset} వద్ద సంఘటన {code}",
        "field_reported.body": "{asset}, {area} వద్ద సంఘటన {code} పై {by} క్షేత్ర నివేదిక సమర్పించారు: {outcome}.\n\n"
                               "గుర్తించినవి: {note}\n\nదయచేసి పరిశీలించి, నిర్ణయాన్ని సిఫార్సు చేయండి లేదా మళ్లీ సందర్శనకు తిప్పి పంపండి:\n{link}",
        "recommended.subject": "మీ ఆమోదం కోసం: {asset} వద్ద సంఘటన {code}",
        "recommended.body": "{asset}, {area} వద్ద సంఘటన {code} ను {recommendation} చేయాలని {by} సిఫార్సు చేశారు.\n{summary}.\n\n"
                            "వారి గమనిక: {note}\n\nదయచేసి ఆమోదించండి, లేదా జిల్లా అధికారికి తిప్పి పంపండి:\n{link}",
        "returned.subject": "మీకు తిప్పి పంపబడింది: {asset} వద్ద సంఘటన {code}",
        "returned.field_report": "{asset}, {area} వద్ద సంఘటన {code} పై మీ క్షేత్ర నివేదికను {by} తిప్పి పంపారు.\n\nవారి గమనిక: {note}\n\n"
                                 "దయచేసి మళ్లీ సందర్శించి లేదా అడిగిన సాక్ష్యాన్ని జోడించి, నివేదికను మళ్లీ సమర్పించండి:\n{link}",
        "returned.recommendation": "{asset}, {area} వద్ద సంఘటన {code} పై మీ సిఫార్సును {by} తిప్పి పంపారు.\n\nవారి గమనిక: {note}\n{link}",
        "outcome.confirmed": "క్షేత్రంలో మార్పు ఉంది",
        "outcome.false_alarm": "క్షేత్రంలో మార్పు లేదు",
        "outcome.cannot_access": "ప్రదేశాన్ని చేరుకోలేకపోయారు",
        "recommendation.confirm": "నిజమైన మార్పుగా నిర్ధారణ",
        "recommendation.dismiss": "నిజమైన మార్పు కాదని తోసిపుచ్చడం",
        "reminder.subject": "గుర్తు: {asset} వద్ద సంఘటన {code} మీ కోసం వేచి ఉంది",
        "reminder.body": "మీకు {notified} న తెలియజేశాం; ఇంకా అందినట్లు నిర్ధారించలేదు.\n\n{summary}.\nఆస్తి: {asset}, {area}.\n{link}",
        "not_acknowledged.subject": "{official} సంఘటన {code} అందినట్లు నిర్ధారించలేదు",
        "not_acknowledged.body": "{asset}, {area} వద్ద సంఘటన {code} గురించి {official} కు {notified} న తెలియజేశాం; "
                                 "48 గంటల్లో అందినట్లు నిర్ధారించలేదు.\n\n{summary}.\n{link}",
        "flag.court": "ఈ ఆస్తిపై కోర్టు కేసు నమోదై ఉంది: ఎవరైనా చర్య తీసుకునే ముందు న్యాయ బృందం చూడాలి.\n",
        "flag.boundary": "సరిహద్దు నిర్ధారించబడలేదు: జోన్‌ను అంచనాగా మాత్రమే చూడండి.\n",
        "flag.citizen": "ఒక పౌరుడు తెలిపారు ({channel}), సూచిక {ref}. వారి మాటలు, ఫోటోలు సంఘటన పేజీలో ఉన్నాయి.\n",
        "satellite_review.subject": "సంఘటన {code} ({asset}) ఉపగ్రహ పరిశీలన: {result}",
        "satellite_review.body": "{summary}.\n\nఆస్తి: {asset}, {area}.\nముందు, తర్వాతి చిత్రాలు సంఘటన పేజీలో ఉన్నాయి:\n{link}",
        "image_series.subject": "సంఘటన {code} ({asset}) ఉపగ్రహ చిత్రాలు సిద్ధం: {n} చిత్రాలు, {start} నుండి {end}",
        "image_series.body": "ప్రదేశం యొక్క {n} చిత్రాలు, {start} నుండి {end} వరకు, పోల్చడానికి సిద్ధంగా ఉన్నాయి.\n{detail}\n\nఆస్తి: {asset}, {area}.\nసంఘటన పేజీని తెరవండి:\n{link}",
        "image_series.failed_subject": "సంఘటన {code} ({asset}) ఉపగ్రహ చిత్రాలు తేలేకపోయాము",
        "review.change_found": "మార్పు కనిపిస్తోంది",
        "review.no_change": "ఇంకా మార్పు కనిపించలేదు",
        "review.no_clear_look": "ఇంకా స్పష్టమైన చిత్రం లేదు",
        "review.failed": "జరగలేదు",
        "area.none": "ప్రాంతం నమోదు కాలేదు",
        "weekly_digest.subject": "వారం {week}: {changed} చోట్ల మార్పులు, {new} కొత్త సంఘటనలు, {waiting} మీ కోసం వేచి ఉన్నాయి",
        "digest.scope": "వారం {week} ({dates}), {scope}.",
        "digest.scope_all": "అన్ని ప్రాంతాలు",
        "digest.scope_areas": "మీ ప్రాంతం: {areas}",
        "digest.watched": "{watched} ప్రదేశాలు పరిశీలనలో: {clear} స్పష్టంగా కనిపించాయి, {no_clear} స్పష్టంగా కనిపించలేదు.",
        "digest.no_clear": "ఈ వారం స్పష్టమైన చిత్రం లేదు: {names}.",
        "digest.changes": "ఈ వారం కనిపించిన మార్పులు:",
        "digest.change": "- {asset}: సుమారు {area_sq_m:,.0f} చ.మీ. {change}, సంఘటన {code}{continues}",
        "digest.continues": " (మళ్ళీ కనిపించింది)",
        "digest.no_changes": "స్పష్టంగా కనిపించిన చోట్ల ఈ వారం మార్పు లేదు.",
        "digest.new": "ఈ వారం కొత్త సంఘటనలు: {count}.",
        "digest.waiting_viewer": "మీ పరిశీలన కోసం వేచి ఉన్నవి: {count}.",
        "digest.waiting_admin": "మీ ఆమోదం కోసం వేచి ఉన్నవి: {count}.",
        "digest.waiting_item": "- {asset} వద్ద {code}, {days} రోజులుగా తెరిచి ఉంది",
        "digest.old": "14 రోజులకు పైగా తెరిచి ఉన్నవి: {count}.",
        "digest.link": "డెస్క్ తెరవండి: {link}",
    },
}


@dataclass(frozen=True)
class Message:
    subject: str
    body: str


def lang(user_language: str | None) -> str:
    return "te" if user_language == "te" else "en"


def t(language: str, key: str, **values) -> str:
    return TEXT[lang(language)][key].format(**values)


def link(path: str) -> str:
    return settings.public_url.rstrip("/") + path


def area_text(area: dict | None, language: str) -> str:
    area = area or {}
    parts = [area.get(k) for k in ("village", "mandal", "district") if area.get(k)]
    return ", ".join(parts) if parts else TEXT[lang(language)]["area.none"]


def summary(p: dict, language: str) -> str:
    """The incident's plain sentence; in Telugu from Telugu labels, so no English is mixed in."""
    if lang(language) == "en":
        return p["summary"]
    if p.get("summary_te"):
        return p["summary_te"]
    what = CHANGE_TE.get(p["change_type"], "మార్పు")
    size = f"సుమారు {p['area_sq_m']:,.0f} చ.మీ. " if p.get("area_sq_m") else ""
    where = f", {ZONE_TE[p['zone']]}" if p.get("zone") in ZONE_TE else ""
    when = f", మొదట {p['first_changed_at']} న కనిపించింది" if p.get("first_changed_at") else ""
    return f"{size}{what}{where}{when}"


def _date(value) -> str:
    if isinstance(value, str):
        value = dt.datetime.fromisoformat(value)
    return f"{value:%d %b %Y}"


def incident_payload(row: dict) -> dict:
    """The facts every incident notification carries, from the incident's list row."""
    return {
        "alert_id": row["id"],
        "code": row["code"],
        "asset_id": row["asset_id"],
        "asset_name": row["asset_name"],
        "asset_name_te": row["asset_name_te"],
        "area": {k: row.get(k) for k in ("district", "mandal", "village")},
        "change_type": row["change_type"],
        "change_label": CHANGE_LABEL.get(row["change_type"], row["change_type"]),
        "zone": row["zone"],
        "zone_label": ZONE_LABEL.get(row["zone"] or "", ""),
        "area_sq_m": row["area_sq_m"],
        "first_changed_at": row["first_changed_at"].isoformat() if row["first_changed_at"] else None,
        "summary": row["summary"],
        "summary_te": row.get("summary_te"),
        "origin": row.get("origin", "satellite"),
        "report_ref": row.get("report_ref"),
        "report_channel": row.get("report_channel"),
        "review_result": row.get("review_result"),
        "review_status": row.get("review_status"),
        "state": row["state"],
        "court_matter": row["court_matter"],
        "boundary_confirmed": row["boundary_confirmed"],
        "opened_at": row["created_at"].isoformat(),
        "link": link(f"/alerts/{row['id']}"),
    }


def compose(kind: str, language: str, p: dict) -> Message:
    language = lang(language)
    if kind == "weekly_digest":
        return digest_message(language, p)
    if kind == "citizen_report" or p.get("report"):
        return report_message(kind, language, p)
    asset = (p.get("asset_name_te") or p["asset_name"]) if language == "te" else p["asset_name"]
    change = CHANGE_TE.get(p["change_type"], p["change_label"]) if language == "te" else p["change_label"]
    values = {
        "code": p["code"], "asset": asset, "change": change, "area": area_text(p.get("area"), language),
        "summary": summary(p, language), "link": p["link"], "opened": _date(p["opened_at"]),
    }
    if kind == "incident_opened":
        flags = ""
        if p.get("court_matter"):
            flags += t(language, "flag.court")
        if not p.get("boundary_confirmed"):
            flags += t(language, "flag.boundary")
        if p.get("unrouted"):
            flags += t(language, "incident_opened.unrouted")
        if p.get("origin") == "citizen":
            from app.citizen import texts as ctexts

            flags = t(language, "flag.citizen", ref=p["report_ref"], channel=ctexts.pick(ctexts.CHANNEL.get(p.get("report_channel"), {"en": ""}), language)) + flags
        return Message(t(language, "incident_opened.subject", **values), t(language, "incident_opened.body", flags=flags, **values))
    if kind == "satellite_review" and p.get("image_series"):  # images an official asked for (D-074)
        s = p["image_series"]
        extra = {"n": s.get("frames", 0), "start": s.get("start", ""), "end": s.get("end", ""), "detail": s.get("detail") or ""}
        subject_key = "image_series.subject" if s.get("status") == "done" else "image_series.failed_subject"
        return Message(t(language, subject_key, **extra, **values), t(language, "image_series.body", **extra, **values))
    if kind == "satellite_review":
        result = t(language, f"review.{p.get('review_result') or 'failed'}")
        return Message(t(language, "satellite_review.subject", result=result, **values), t(language, "satellite_review.body", **values))
    if kind == "incident_decided":
        decision = DECISION[language][p["decision"]]
        return Message(t(language, "incident_decided.subject", decision=decision, **values),
                       t(language, "incident_decided.body", decision=decision, note=p.get("note") or "", **values))
    if kind == "incident_assigned":
        return Message(t(language, "incident_assigned.subject", **values),
                       t(language, "incident_assigned.body", by=p.get("by") or "", note=p.get("note") or "", **values))
    if kind == "field_reported":
        outcome = t(language, f"outcome.{p.get('outcome') or 'confirmed'}")
        return Message(t(language, "field_reported.subject", **values),
                       t(language, "field_reported.body", by=p.get("by") or "", outcome=outcome, note=p.get("note") or "", **values))
    if kind == "recommended":
        rec = t(language, f"recommendation.{p.get('recommendation') or 'confirm'}")
        return Message(t(language, "recommended.subject", **values),
                       t(language, "recommended.body", by=p.get("by") or "", recommendation=rec, note=p.get("note") or "", **values))
    if kind == "returned":
        what = "returned.field_report" if p.get("what") == "field_report" else "returned.recommendation"
        return Message(t(language, "returned.subject", **values), t(language, what, by=p.get("by") or "", note=p.get("note") or "", **values))
    if kind == "reminder":
        return Message(t(language, "reminder.subject", **values),
                       t(language, "reminder.body", notified=_date(p["notified_at"]), **values))
    if kind == "not_acknowledged":
        return Message(t(language, "not_acknowledged.subject", official=p["official_name"], **values),
                       t(language, "not_acknowledged.body", official=p["official_name"], notified=_date(p["notified_at"]), **values))
    raise ValueError(f"Unknown notification kind {kind}")


REPORT_TEXT = {
    "en": {
        "subject": "Citizen report {code}: {what} at {asset}",
        "body": "A citizen reported: {what}.\nPlace: {asset}, {area}.\n{description}Received by {channel} on {opened}.\n{flags}"
                "Please check it against the satellite images and records, record your check and acknowledge this message:\n{link}",
        "reminder.subject": "Reminder: citizen report {code} at {asset} is waiting for you",
        "reminder.body": "You were notified on {notified} and have not acknowledged it yet.\n\n{what}.\nPlace: {asset}, {area}.\n{link}",
        "not_acknowledged.subject": "{official} has not acknowledged citizen report {code}",
        "not_acknowledged.body": "{official} was notified on {notified} about citizen report {code} at {asset}, {area}, "
                                 "and has not acknowledged it within 48 hours.\n{link}",
        "description": "In their words: \"{text}\"\n",
        "flag.incident": "It is next to incident {incident}, which is open.\n",
        "flag.not_watched": "The place is not on the watch list: add it as a location, or pass the report to the right department.\n",
        "flag.no_place": "No pin was given: place it from the description.\n",
        "flag.repeat_false": "Earlier reports from the same source were closed as false.\n",
    },
    "te": {
        "subject": "పౌరుల సమాచారం {code}: {asset} వద్ద {what}",
        "body": "ఒక పౌరుడు తెలిపారు: {what}.\nప్రదేశం: {asset}, {area}.\n{description}{opened} న {channel} ద్వారా అందింది.\n{flags}"
                "దయచేసి ఉపగ్రహ చిత్రాలు, రికార్డులతో పరిశీలించి, మీ పరిశీలనను నమోదు చేసి, ఈ సందేశం అందినట్లు నిర్ధారించండి:\n{link}",
        "reminder.subject": "గుర్తు: {asset} వద్ద పౌరుల సమాచారం {code} మీ కోసం వేచి ఉంది",
        "reminder.body": "మీకు {notified} న తెలియజేశాం; ఇంకా అందినట్లు నిర్ధారించలేదు.\n\n{what}.\nప్రదేశం: {asset}, {area}.\n{link}",
        "not_acknowledged.subject": "{official} పౌరుల సమాచారం {code} అందినట్లు నిర్ధారించలేదు",
        "not_acknowledged.body": "{asset}, {area} వద్ద పౌరుల సమాచారం {code} గురించి {official} కు {notified} న తెలియజేశాం; "
                                 "48 గంటల్లో అందినట్లు నిర్ధారించలేదు.\n{link}",
        "description": "వారి మాటల్లో: \"{text}\"\n",
        "flag.incident": "ఇది తెరిచి ఉన్న సంఘటన {incident} పక్కనే ఉంది.\n",
        "flag.not_watched": "ఈ ప్రదేశం పరిశీలన జాబితాలో లేదు: దాన్ని ప్రదేశంగా చేర్చండి, లేదా సంబంధిత శాఖకు పంపండి.\n",
        "flag.no_place": "పిన్ ఇవ్వలేదు: వివరణ ఆధారంగా ప్రదేశాన్ని గుర్తించండి.\n",
        "flag.repeat_false": "ఇదే మూలం నుండి వచ్చిన గత సమాచారాలు తప్పుడువిగా ముగిశాయి.\n",
    },
}


def report_message(kind: str, language: str, p: dict) -> Message:
    from app.citizen import texts as ctexts

    tx = REPORT_TEXT[language]
    asset = (p.get("asset_name_te") or p["asset_name"]) if language == "te" else p["asset_name"]
    what = p.get("what_te") if language == "te" else p["what_label"]
    values = {"code": p["code"], "asset": asset, "what": what, "area": area_text(p.get("area"), language), "link": p["link"],
              "opened": _date(p["opened_at"]), "channel": ctexts.pick(ctexts.CHANNEL.get(p.get("channel"), {"en": p.get("channel", "")}), language)}
    if kind == "citizen_report":
        flags = ""
        if p.get("incident_code"):
            flags += tx["flag.incident"].format(incident=p["incident_code"])
        if p.get("not_watched") and not p.get("no_place"):
            flags += tx["flag.not_watched"]
        if p.get("no_place"):
            flags += tx["flag.no_place"]
        if p.get("repeat_false"):
            flags += tx["flag.repeat_false"]
        if p.get("unrouted") and not p.get("not_watched"):
            flags += t(language, "incident_opened.unrouted")
        description = tx["description"].format(text=p["description"]) if p.get("description") else ""
        return Message(tx["subject"].format(**values), tx["body"].format(flags=flags, description=description, **values))
    if kind == "reminder":
        return Message(tx["reminder.subject"].format(**values), tx["reminder.body"].format(notified=_date(p["notified_at"]), **values))
    if kind == "not_acknowledged":
        return Message(tx["not_acknowledged.subject"].format(official=p["official_name"], **values),
                       tx["not_acknowledged.body"].format(official=p["official_name"], notified=_date(p["notified_at"]), **values))
    raise ValueError(f"Unknown notification kind {kind}")


def digest_message(language: str, d: dict) -> Message:
    f = d["figures"]
    names = lambda items: ", ".join((i.get("asset_name_te") or i["asset_name"]) if language == "te" else i["asset_name"] for i in items)  # noqa: E731
    scope = t(language, "digest.scope_all") if d["scope"] == "all" else t(language, "digest.scope_areas", areas="; ".join(d["areas"]))
    lines = [
        t(language, "digest.scope", week=d["week"], dates=f"{_date(d['from'])} to {_date(d['to'])}", scope=scope),
        t(language, "digest.watched", watched=f["watched"], clear=f["clear_look"], no_clear=f["no_clear_look"]),
    ]
    if d["no_clear_look"]:
        lines.append(t(language, "digest.no_clear", names=names(d["no_clear_look"])))
    lines.append("")
    if d["changes"]:
        lines.append(t(language, "digest.changes"))
        for c in d["changes"]:
            asset = (c.get("asset_name_te") or c["asset_name"]) if language == "te" else c["asset_name"]
            change = CHANGE_TE.get(c["change_type"], c["change_label"]) if language == "te" else c["change_label"]
            lines.append(t(language, "digest.change", asset=asset, change=change, area_sq_m=c["area_sq_m"] or 0,
                           code=c.get("alert_code") or "-", continues=t(language, "digest.continues") if c.get("continues") else ""))
    else:
        lines.append(t(language, "digest.no_changes"))
    lines += ["", t(language, "digest.new", count=f["new_incidents"])]
    if d["role"] != "admin":  # the admin takes no step on an incident (D-067)
        lines.append(t(language, "digest.waiting_admin" if d["role"] == "senior_official" else "digest.waiting_viewer", count=f["waiting_for_you"]))
        for w in d["waiting"][:10]:
            asset = (w.get("asset_name_te") or w["asset_name"]) if language == "te" else w["asset_name"]
            lines.append(t(language, "digest.waiting_item", code=w["code"], asset=asset, days=w["days_open"]))
    lines.append(t(language, "digest.old", count=f["open_over_14_days"]))
    lines += ["", t(language, "digest.link", link=d["link"])]
    subject = t(language, "weekly_digest.subject", week=d["week"], changed=f["changed"], new=f["new_incidents"], waiting=f["waiting_for_you"])
    return Message(subject, "\n".join(lines))
