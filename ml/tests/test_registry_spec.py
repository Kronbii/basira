"""Registry/spec validation — runs WITHOUT torch.

These tests guard the facts that decide what a real checkpoint is fed and how
its logits are read. A wrong input size, a wrong normalization constant or a
label map that is off by one index does not crash anything: it silently
produces a confident, wrong diagnosis. So they are asserted here, in the
suite that runs on every install.

Every architectural constant below was verified against the actual checkpoint
files in ml/weights/ (see the adapter docstrings for the key-match evidence).
"""

from __future__ import annotations

import pytest

from service.explain.routing import saliency_method_for
from service.labels import CANONICAL_LABELS
from service.registry import (
    NORMALIZATION_DEFAULT_KEY,
    HeadSpec,
    ModelSpec,
    Registry,
)

REGISTRY = Registry.load()
SPECS = {spec.model_id: spec for spec in REGISTRY.specs}

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


def test_registry_loads_the_three_council_members() -> None:
    assert list(SPECS) == ["retfound_green", "visionfm", "hrvrl"]


# -- architecture facts -------------------------------------------------------


@pytest.mark.parametrize(
    "model_id,input_size,arch,framework,feature_mode,embedding_dim",
    [
        # 784 pos_embed positions = (392/14)^2 pins the input size.
        ("retfound_green", 392, "vit_small_patch14_reg4_dinov2", "timm", "avg_pool", 384),
        # VisionFM's published heads consume 4 x 768 concatenated CLS tokens.
        ("visionfm", 224, "vit_base_patch16_224", "timm", "cls_last4_concat", 3072),
        # HRVRL is a TRUNCATED ConvNeXt-T: features[:6] -> 384ch, not 768.
        ("hrvrl", 512, "convnext_tiny", "torchvision", "gap", 384),
    ],
)
def test_verified_architecture_fields(
    model_id: str,
    input_size: int,
    arch: str,
    framework: str,
    feature_mode: str,
    embedding_dim: int,
) -> None:
    spec = SPECS[model_id]
    assert spec.input_size == input_size
    assert spec.arch == arch
    assert spec.framework == framework
    assert spec.feature_mode == feature_mode
    assert spec.embedding_dim == embedding_dim


def test_hrvrl_truncation_is_declared() -> None:
    """features[:6] is what makes the embedding 384-d instead of 768-d."""
    assert SPECS["hrvrl"].encoder_truncate == 6


def test_visionfm_cls_concat_dim_is_four_blocks_of_768() -> None:
    assert SPECS["visionfm"].embedding_dim == 4 * 768


def test_checkpoint_layout_fields() -> None:
    """The state-dict keys/prefixes verified by inspecting the real files."""
    assert SPECS["retfound_green"].encoder_state_key is None  # raw state dict
    assert SPECS["retfound_green"].encoder_key_prefix == ""
    assert SPECS["visionfm"].encoder_state_key == "visionfm_state_dict"
    assert SPECS["hrvrl"].encoder_state_key is None  # raw state dict
    assert SPECS["hrvrl"].encoder_key_prefix == "sn_unet."


def test_encoder_files_point_at_the_downloaded_names() -> None:
    assert SPECS["retfound_green"].encoder_file == "retfoundgreen_statedict.pth"
    assert SPECS["hrvrl"].encoder_file == "hrvrl_G_pretrain.pkl"
    visionfm = SPECS["visionfm"]
    assert visionfm.encoder_file_for("fundus") == "visionfm_fundus_weights.pth"
    assert visionfm.encoder_file_for("oct") == "visionfm_oct_weights.pth"


# -- normalization ------------------------------------------------------------


def test_every_model_resolves_a_normalization_for_every_modality() -> None:
    for spec in REGISTRY.specs:
        for modality in spec.modalities:
            norm = spec.normalization_for(modality)
            assert len(norm.mean) == 3
            assert len(norm.std) == 3
            assert all(component > 0 for component in norm.std)


def test_retfound_green_uses_half_normalization_not_imagenet() -> None:
    norm = SPECS["retfound_green"].normalization_for("fundus")
    assert norm.mean == (0.5, 0.5, 0.5)
    assert norm.std == (0.5, 0.5, 0.5)
    assert norm.mean != IMAGENET_MEAN


def test_visionfm_normalization_is_modality_specific() -> None:
    fundus = SPECS["visionfm"].normalization_for("fundus")
    oct_norm = SPECS["visionfm"].normalization_for("oct")
    assert fundus.mean == (0.42374, 0.26095, 0.12840)
    assert fundus.std == (0.29483, 0.20167, 0.13668)
    assert oct_norm.mean == (0.21092, 0.21092, 0.21092)
    assert oct_norm.std == (0.17599, 0.17599, 0.17599)
    # The whole point of per-modality normalization.
    assert fundus.mean != oct_norm.mean
    assert fundus.mean != IMAGENET_MEAN


def test_hrvrl_uses_imagenet_normalization() -> None:
    norm = SPECS["hrvrl"].normalization_for("fundus")
    assert norm.mean == IMAGENET_MEAN
    assert norm.std == IMAGENET_STD


def test_hrvrl_pads_to_square() -> None:
    assert SPECS["hrvrl"].preprocess == "square_pad"


# -- modalities ---------------------------------------------------------------


def test_only_visionfm_serves_oct() -> None:
    """RETFound-Green and HRVRL are colour-fundus only (no OCT pretraining)."""
    assert SPECS["retfound_green"].modalities == ("fundus",)
    assert SPECS["hrvrl"].modalities == ("fundus",)
    assert set(SPECS["visionfm"].modalities) == {"fundus", "oct"}


# -- label spaces -------------------------------------------------------------


def test_spec_label_maps_target_canonical_labels_only() -> None:
    for spec in REGISTRY.specs:
        assert set(spec.label_map.values()) <= set(CANONICAL_LABELS)
        # Every native label the fallback space can emit has a target.
        assert set(spec.native_labels) <= set(spec.label_map)


def test_head_label_maps_are_total_and_canonical() -> None:
    for spec in REGISTRY.specs:
        for head in spec.heads:
            assert set(head.label_map) == set(head.native_labels), head.head_id
            assert set(head.label_map.values()) <= set(CANONICAL_LABELS), head.head_id


def test_dr_grading_heads_cover_the_whole_icdr_scale() -> None:
    """The five ICDR grades must land on the five distinct canonical DR labels.

    An off-by-one here would report proliferative DR as severe (or normal as
    mild) on every single image, which is exactly the kind of silent error
    that reaches a patient.
    """
    expected = [
        "normal",
        "dr_mild",
        "dr_moderate",
        "dr_severe",
        "dr_proliferative",
    ]
    for head_id in ("idrid", "messidor2", "aptos2019"):
        head = SPECS["visionfm"].head_by_id(head_id)
        assert head is not None, head_id
        assert head.num_classes == 5, head_id
        mapped = [head.label_map[label] for label in head.native_labels]
        assert mapped == expected, head_id
        assert head.label_order_verified is True, head_id


def test_council_label_maps_cover_the_canonical_space() -> None:
    """Across the council, every canonical label is reachable by some model.

    A canonical label no model can ever emit would be dead weight in the
    consensus vector.
    """
    reachable: set[str] = set()
    for spec in REGISTRY.specs:
        reachable |= set(spec.label_map.values())
        for head in spec.heads:
            reachable |= set(head.label_map.values())
    assert reachable == set(CANONICAL_LABELS)


# -- heads / encoder-only ------------------------------------------------------


def test_only_visionfm_publishes_trained_heads() -> None:
    """RETFound-Green and HRVRL publish encoders only — they must not predict."""
    assert SPECS["retfound_green"].heads == ()
    assert SPECS["hrvrl"].heads == ()
    assert SPECS["retfound_green"].has_published_head is False
    assert SPECS["hrvrl"].has_published_head is False
    assert SPECS["visionfm"].has_published_head is True


def test_encoder_only_models_resolve_no_head() -> None:
    for model_id in ("retfound_green", "hrvrl"):
        assert SPECS[model_id].resolve_head("fundus") is None


def test_visionfm_default_heads_are_idrid_and_octid() -> None:
    visionfm = SPECS["visionfm"]
    fundus_head = visionfm.resolve_head("fundus")
    oct_head = visionfm.resolve_head("oct")
    assert fundus_head is not None and fundus_head.head_id == "idrid"
    assert oct_head is not None and oct_head.head_id == "octid"
    # IDRiD is the default because it yields real DR grades.
    assert fundus_head.num_classes == 5


def test_head_override_selects_a_different_published_head() -> None:
    head = SPECS["visionfm"].resolve_head("fundus", override="papila")
    assert head is not None
    assert head.head_id == "papila"


def test_head_override_is_ignored_when_unknown_or_wrong_modality() -> None:
    visionfm = SPECS["visionfm"]
    # Unknown id -> fall back to the default rather than serving nothing.
    assert visionfm.resolve_head("fundus", override="not_a_head").head_id == "idrid"
    # OCT head requested for fundus -> refused, default served instead.
    assert visionfm.resolve_head("fundus", override="octid").head_id == "idrid"


def test_every_published_head_declares_its_modality_and_state_key() -> None:
    for spec in REGISTRY.specs:
        for head in spec.heads:
            assert head.modality in spec.modalities
            assert head.state_key == "classifier_state_dict"
            assert head.file.endswith(".pth")


# -- saliency routing ---------------------------------------------------------


def test_saliency_routing_per_architecture() -> None:
    """Attention rollout for ViTs; a CAM for the convnet."""
    assert saliency_method_for(SPECS["retfound_green"].arch) == "attention_rollout"
    assert saliency_method_for(SPECS["visionfm"].arch) == "attention_rollout"
    assert saliency_method_for(SPECS["hrvrl"].arch, has_head=True) == "grad_cam"
    # Without a head there is no class score to differentiate.
    assert saliency_method_for(SPECS["hrvrl"].arch, has_head=False) == "activation_cam"
    assert saliency_method_for("some_unknown_net") == "none"


# -- spec validation ----------------------------------------------------------


def _minimal_spec_kwargs(**overrides):
    base = dict(
        model_id="test",
        display_name="Test",
        version="0.1.0",
        modalities=("fundus",),
        framework="timm",
        arch="vit_base_patch16_224",
        input_size=224,
        feature_mode="avg_pool",
        embedding_dim=768,
        encoder_file="e.pth",
        normalization={NORMALIZATION_DEFAULT_KEY: {"mean": [0.5] * 3, "std": [0.5] * 3}},
        temperature=1.0,
        mock_noise=0.3,
        native_labels=("normal",),
        label_map={"normal": "normal"},
    )
    base.update(overrides)
    return base


def test_spec_rejects_non_canonical_label_map_target() -> None:
    with pytest.raises(ValueError, match="not canonical"):
        ModelSpec(**_minimal_spec_kwargs(label_map={"normal": "made_up_disease"}))


def test_spec_rejects_missing_normalization_for_a_modality() -> None:
    with pytest.raises(ValueError, match="no normalization"):
        ModelSpec(
            **_minimal_spec_kwargs(
                modalities=("fundus", "oct"),
                normalization={"fundus": {"mean": [0.5] * 3, "std": [0.5] * 3}},
            )
        )


def test_spec_rejects_zero_std() -> None:
    with pytest.raises(ValueError, match="std must be positive"):
        ModelSpec(
            **_minimal_spec_kwargs(
                normalization={
                    NORMALIZATION_DEFAULT_KEY: {"mean": [0.5] * 3, "std": [0.0] * 3}
                }
            )
        )


def test_spec_rejects_torchvision_without_truncation() -> None:
    with pytest.raises(ValueError, match="encoder_truncate"):
        ModelSpec(**_minimal_spec_kwargs(framework="torchvision", arch="convnext_tiny"))


def test_spec_rejects_default_head_that_does_not_exist() -> None:
    with pytest.raises(ValueError, match="not a declared head"):
        ModelSpec(**_minimal_spec_kwargs(default_heads={"fundus": "ghost"}))


def test_spec_rejects_nonpositive_temperature() -> None:
    with pytest.raises(ValueError, match="temperature must be positive"):
        ModelSpec(**_minimal_spec_kwargs(temperature=0.0))


def test_head_spec_rejects_partial_label_map() -> None:
    """A native label with no canonical target would silently become "other"."""
    with pytest.raises(ValueError, match="missing from label_map"):
        HeadSpec(
            head_id="h",
            file="h.pth",
            modality="fundus",
            native_labels=("a", "b"),
            label_map={"a": "normal"},
        )


def test_head_spec_rejects_label_map_entries_not_in_native_labels() -> None:
    with pytest.raises(ValueError, match="not in native_labels"):
        HeadSpec(
            head_id="h",
            file="h.pth",
            modality="fundus",
            native_labels=("a",),
            label_map={"a": "normal", "typo": "amd"},
        )
