"""12 made-up sample properties, added by services.prepare_database()."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Property

# title, type, listing, area, price AED (rent = per year), beds, baths, sq ft, available, description
SAMPLES = [
    ("Marina View Studio", "Studio", "rent", "Dubai Marina", 65_000, 0, 1, 450, True,
     "Furnished studio with a balcony facing the water and a short walk to the tram."),
    ("Two-Bed Apartment near Marina Walk", "Apartment", "rent", "Dubai Marina", 140_000, 2, 2, 1250, True,
     "Bright two-bedroom with an open kitchen, covered parking and pool access."),
    ("High-Floor Marina Three-Bed", "Apartment", "sale", "Dubai Marina", 3_200_000, 3, 4, 1900, True,
     "Corner unit with floor-to-ceiling windows, maid's room and two parking bays."),
    ("JVC Garden One-Bed", "Apartment", "rent", "JVC", 70_000, 1, 2, 780, True,
     "One-bedroom overlooking a landscaped courtyard, with gym and children's play area."),
    ("JVC Family Two-Bed", "Apartment", "rent", "JVC", 98_000, 2, 3, 1200, True,
     "Spacious two-bedroom with study nook, built-in wardrobes and covered parking."),
    ("Four-Bed Townhouse in JVC", "Townhouse", "sale", "JVC", 2_600_000, 4, 5, 2900, True,
     "Townhouse over three levels with a private garden and roof terrace."),
    ("Canal-Side One-Bed", "Apartment", "rent", "Business Bay", 95_000, 1, 2, 820, True,
     "One-bedroom near the canal promenade, a few minutes from the metro."),
    ("Business Bay Investor Studio", "Studio", "sale", "Business Bay", 780_000, 0, 1, 420, True,
     "Compact studio with fitted kitchen and shared pool in a central tower."),
    ("Executive Two-Bed, Business Bay", "Apartment", "sale", "Business Bay", 1_850_000, 2, 3, 1300, False,
     "Two-bedroom with skyline views. Currently under offer."),
    ("Downtown Boulevard One-Bed", "Apartment", "rent", "Downtown", 120_000, 1, 1, 850, True,
     "One-bedroom on the boulevard with cafes and shops at street level."),
    ("Downtown Skyline Two-Bed", "Apartment", "sale", "Downtown", 2_900_000, 2, 3, 1400, True,
     "Two-bedroom with a wide balcony, concierge and residents' pool."),
    ("Downtown Three-Bed Residence", "Apartment", "rent", "Downtown", 260_000, 3, 4, 2100, True,
     "Large three-bedroom with separate dining area and two parking bays."),
]


def seed(db: Session) -> int:
    """Adds the samples once; safe to repeat. The caller commits."""
    if db.scalar(select(Property.id).where(Property.session_id.is_(None)).limit(1)):
        return 0
    keys = ("title", "property_type", "listing_type", "area", "price", "bedrooms", "bathrooms",
            "size_sqft", "available", "description")
    for number, values in enumerate(SAMPLES, start=1):
        db.add(Property(**dict(zip(keys, values)), images=[f"/images/property-{number:02}.jpg"]))
    db.flush()
    return len(SAMPLES)
