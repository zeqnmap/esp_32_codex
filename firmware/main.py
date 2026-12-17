from machine import reset

try:
    with open("pet-disabled.flag"):
        disabled = True
except OSError:
    disabled = False

if not disabled:
    try:
        from pet_app import Pet
        pet = Pet()
    except Exception as error:
        print("MATRIX WARN PET startup:", error)
        disabled = True

if disabled:
    import matrix_legacy
else:
    try:
        pet.run()
    except KeyboardInterrupt:
        raise
    except Exception as error:
        print("MATRIX WARN PET loop:", error)
        reset()
