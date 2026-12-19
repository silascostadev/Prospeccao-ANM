from prospec.dominio.documento import formatar_documento


def test_cnpj_pontuado():
    assert formatar_documento("12345678000199") == "12.345.678/0001-99"
    assert formatar_documento("33444555000166") == "33.444.555/0001-66"


def test_cpf_mascarado_e_outros_ficam_como_estao():
    assert formatar_documento("***456789**") == "***456789**"
    assert formatar_documento("12.345.678/0001-99") == "12.345.678/0001-99"
    assert formatar_documento("1234567800019") == "1234567800019"  # 13 dígitos: não é CNPJ
    assert formatar_documento("não informado") == "não informado"
    assert formatar_documento(None) is None
    assert formatar_documento("") == ""


def test_varios_documentos_separados():
    assert formatar_documento("***111222**; 98765432000155") == "***111222**; 98.765.432/0001-55"
