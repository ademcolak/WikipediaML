"""MLP ileri geçiş biçimleri (eğitilmemiş model; yalnız şekil/sözleşme testleri)."""
import pytest

torch = pytest.importorskip("torch")

from models.mlp_scorer import MLPScorer, MLPScorerWithAttention, create_mlp_scorer  # noqa: E402

DIM = 32


def _batch(n):
    g = torch.Generator().manual_seed(0)
    return tuple(torch.randn(n, DIM, generator=g) for _ in range(3))


@pytest.mark.parametrize("batch_size", [1, 2, 17])
def test_basic_forward_shape_and_sign(mlp, batch_size):
    out = mlp(*_batch(batch_size))
    assert out.shape == (batch_size, 1)
    assert out.dtype == torch.float32
    assert (out >= 0).all()          # ReLU: mesafe negatif olamaz
    assert torch.isfinite(out).all()


def test_eval_mode_is_deterministic_and_batch_independent(mlp):
    s, t, c = _batch(8)
    full = mlp(s, t, c)
    again = mlp(s, t, c)
    assert torch.equal(full, again)
    # eval kipinde bir satırın çıktısı batch'teki diğer satırlara bağlı değil
    single = torch.cat([mlp(s[i:i + 1], t[i:i + 1], c[i:i + 1]) for i in range(8)])
    assert torch.allclose(full, single, atol=1e-6)


def test_predict_distance_switches_to_eval_and_no_grad():
    model = MLPScorer(embedding_dim=DIM, hidden_dims=(16, 8))
    model.train()
    out = model.predict_distance(*_batch(4))
    assert out.shape == (4, 1)
    assert not model.training
    assert not out.requires_grad


def test_train_mode_backward_pass():
    model = MLPScorer(embedding_dim=DIM, hidden_dims=(16, 8), dropout=0.1)
    model.train()
    with torch.no_grad():
        model.network[-1].bias.fill_(1.0)   # ReLU ölü bölgede kalmasın
    out = model(*_batch(8))
    out.sum().backward()
    assert model.network[0].weight.grad is not None


def test_wrong_embedding_dim_raises(mlp):
    bad = torch.randn(2, DIM + 1)
    with pytest.raises(RuntimeError):
        mlp(bad, bad, bad)


def test_attention_variant_shape():
    model = MLPScorerWithAttention(embedding_dim=DIM, hidden_dims=(16,), attention_heads=4)
    model.eval()
    out = model(*_batch(5))
    assert out.shape == (5, 1)
    assert (out >= 0).all()


def test_factory():
    assert isinstance(create_mlp_scorer("basic", DIM, hidden_dims=(8,)), MLPScorer)
    assert isinstance(create_mlp_scorer("attention", DIM, hidden_dims=(8,)), MLPScorerWithAttention)
    with pytest.raises(ValueError):
        create_mlp_scorer("yok", DIM)
