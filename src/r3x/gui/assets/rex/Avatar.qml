import QtQuick
import QtQuick3D
import QtQuick3D.Helpers

Item {
    id: root
    // Cross the QVariant boundary once per change, shared by all mesh delegates.
    readonly property real portraitYaw: rig ? rig.portraitYaw : 0
    readonly property var poses: rig ? rig.transforms : ({})
    readonly property var lamps: rig ? rig.ledColors : []
    View3D {
        anchors.fill: parent
        camera: portraitCamera
        environment: ExtendedSceneEnvironment {
            glowEnabled: true
            glowLevel: ExtendedSceneEnvironment.Two
            glowHDRMinimumValue: 2.0
            glowBlendMode: ExtendedSceneEnvironment.Additive
            glowIntensity: 0.08
            backgroundMode: SceneEnvironment.Color
            clearColor: "#07111a"
            antialiasingMode: SceneEnvironment.MSAA
            antialiasingQuality: SceneEnvironment.Medium
            lightProbe: Texture { textureData: rig ? rig.lightProbe : null }
            probeExposure: 0.40
            // Short-range occlusion holds the joints and base against adjacent metal.
            aoEnabled: true
            aoSampleRate: 2
            aoDither: false
            aoStrength: 64
            aoDistance: 5
            aoSoftness: 22
            aoBias: 0.05
            tonemapMode: SceneEnvironment.TonemapModeAces
            specularAAEnabled: true
        }
        Node {
            position: Qt.vector3d(0, 49, 0)
            // At 208 cm, a 10 degree incline places the lens at awake eye height (85 cm).
            eulerRotation: Qt.vector3d(-10, root.portraitYaw, 0)
            PerspectiveCamera {
                id: portraitCamera
                z: 208
                clipNear: 70
                clipFar: 410
                // Fit both portrait and wide panes at the torso plane.
                fieldOfView: 2 * Math.atan(Math.max(127, 114 * root.height / Math.max(1, root.width))
                                           / (2 * z)) * 180 / Math.PI
            }
        }
        Bay { eulerRotation.y: root.portraitYaw }
        // One shadow map for the overhead key.
        DirectionalLight {
            eulerRotation: Qt.vector3d(-58, -13, 0)
            color: "#ffdfb5"; brightness: 2.3
            castsShadow: true; shadowFactor: 98
            shadowMapQuality: Light.ShadowMapQualityHigh
            shadowFilter: 1; shadowBias: 0.015
        }
        // Camera yaw is 22 degrees. Each side bank supplies one grazing light
        // behind the body, with the individual strips reflected by the probe.
        DirectionalLight { eulerRotation: Qt.vector3d(-9, -106, 0); color: "#6adfff"; brightness: 0.82 }
        DirectionalLight { eulerRotation: Qt.vector3d(-9, 156, 0); color: "#6adfff"; brightness: 1.38 }
        Texture { id: alloy; source: "alloy.png"; generateMipmaps: true; mipFilter: Texture.Linear }
        Texture { id: visorTexture; source: "visor_stripes.svg" }
        Node {
            PrincipledMaterial { id: structure; baseColor: "#1b3247"; metalness: 0.55; roughness: 0.7 }
            PrincipledMaterial { id: deck; baseColor: "#253747"; metalness: 0.45; roughness: 0.8 }
            PrincipledMaterial { id: trim; baseColor: "#ae692a"; metalness: 0.55; roughness: 0.6 }
            Model { source: "#Cylinder"; position: Qt.vector3d(0,-3,0); scale: Qt.vector3d(0.96,0.025,0.96); materials: structure }
            Model { source: "#Cylinder"; position: Qt.vector3d(0,-1.7,0); scale: Qt.vector3d(0.90,0.008,0.90); materials: trim }
            Model { source: "#Cylinder"; position: Qt.vector3d(0,-0.8,0); scale: Qt.vector3d(0.86,0.016,0.86); materials: deck }
            Model { source: "#Cylinder"; y: 0.03; scale: Qt.vector3d(0.63,0.001,0.63); materials: structure }
            Model { source: "#Cylinder"; y: 0.1; scale: Qt.vector3d(0.6,0.001,0.6); materials: deck }
        }
        Texture {
            id: barEmission
            textureData: rig ? rig.barTexture : null
            magFilter: Texture.Nearest
            minFilter: Texture.Nearest
        }
        Texture {
            id: resinEmission
            textureData: rig ? rig.mouthTexture : null
            tilingModeHorizontal: Texture.ClampToEdge
            tilingModeVertical: Texture.ClampToEdge
        }
        Node {
            eulerRotation.x: -90
            scale: Qt.vector3d(100, 100, 100)
            Repeater3D {
                model: rig ? rig.batches : []
                delegate: Model {
                    required property var modelData
                    receivesShadows: true
                    geometry: modelData.geometry
                    position: rig ? root.poses[modelData.group].position : Qt.vector3d(0,0,0)
                    rotation: rig ? root.poses[modelData.group].rotation : Qt.quaternion(1,0,0,0)
                    materials: PrincipledMaterial {
                        readonly property string kind: modelData.kind
                        readonly property color lamp: !rig ? "black" : kind === "eye" ? rig.eyeColor
                                                      : kind === "led" ? root.lamps[modelData.lamp] : "black"
                        baseColorMap: kind === "visor" ? visorTexture
                                      : kind === "surface" && modelData.id !== "spring" ? alloy : null
                        baseColor: kind === "visor" ? "white" : kind === "led" || kind === "eye" ? lamp
                                   : kind === "mouth" ? "#202a32" : modelData.color
                        metalness: kind === "surface" || kind === "visor" ? modelData.metalness : 0
                        // Brushed head plates and paint spread out the overhead highlight.
                        readonly property bool headPlate: modelData.group === "head" && kind === "surface"
                        roughness: Math.max(headPlate ? 0.61 : kind === "visor" ? 0.54
                                            : modelData.group === "neck" ? 0.18 : 0.39, modelData.roughness)
                        emissiveMap: kind === "mouth" ? resinEmission : kind === "bars" ? barEmission : null
                        cullMode: Material.NoCulling
                        emissiveFactor: kind === "mouth" ? Qt.vector3d(7, 7, 7)
                                        : kind === "bars" ? Qt.vector3d(2, 2, 2)
                                        : Qt.vector3d(lamp.r, lamp.g, lamp.b).times(kind === "eye" ? 4.5 : 1.8)
                    }
                }
            }
        }
    }
    Item {
        anchors.fill: parent
        Text {
            anchors { top: parent.top; left: parent.left; margins: 18 }
            text: "BATUU    /    BAY 03"
            color: "#9ce5ff"; font.pixelSize: 10; font.letterSpacing: 2
        }
        Text {
            anchors { bottom: parent.bottom; left: parent.left; margins: 18 }
            text: "BLACK SPIRE OUTPOST"
            color: "#b1d8ec"; font.pixelSize: 9; font.letterSpacing: 1.5
        }
    }
}
