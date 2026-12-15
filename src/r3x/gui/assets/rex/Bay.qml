import QtQuick
import QtQuick3D

// Centimetres, Y up. The rear bulkhead meets the deck at y = -3.
// Keep the large room meshes out of the directional light's caster bounds.
Node {
    component Panel: Model {
        source: "#Cube"
        castsShadows: false
        materials: steel
    }
    PrincipledMaterial {
        id: steel
        baseColor: "#3a5567"
        baseColorMap: Texture { source: "alloy.png"; generateMipmaps: true; mipFilter: Texture.Linear }
        metalness: 0.42
        roughness: 0.69
    }
    PrincipledMaterial { id: edge; emissiveFactor: Qt.vector3d(.008,.015,.023); baseColor: "#1d3040"; metalness: 0.6; roughness: 0.54 }
    PrincipledMaterial {
        id: housing
        baseColor: "#182a34"
        emissiveMap: Texture { source: "fixture.svg"; generateMipmaps: true; mipFilter: Texture.Linear }
        emissiveFactor: Qt.vector3d(.42,.59,.71)
    }
    PrincipledMaterial { id: amber; baseColor: "#a16224"; emissiveFactor: Qt.vector3d(0.81,0.34,0.08) }
    PrincipledMaterial { id: tube; baseColor: "#335d6e"; emissiveFactor: Qt.vector3d(0.26,0.68,0.92) }
    Model {
        source: "#Rectangle"
        castsShadows: false
        y: -3
        eulerRotation.x: -90
        scale: Qt.vector3d(4.8, 3.2, 1)
        materials: PrincipledMaterial {
            baseColor: "#617480"
            emissiveMap: Texture { source: "deck_light.svg" }
            emissiveFactor: Qt.vector3d(.1,.14,.17)
            baseColorMap: Texture {
                source: "deck.svg"
                scaleU: 12; scaleV: 8
                generateMipmaps: true; mipFilter: Texture.Linear
            }
            metalness: 0.42; roughness: 0.58
        }
    }
    Panel { position: Qt.vector3d(0,97,-86); scale: Qt.vector3d(4.8,2,0.04); materials: edge }
    Model {
        source: "#Rectangle"
        castsShadows: false
        position: Qt.vector3d(0,75,-83.8)
        scale: Qt.vector3d(1.04,1.56,1)
        materials: PrincipledMaterial {
            baseColorMap: Texture { id: door; source: "bay_wall.svg"; generateMipmaps: true; mipFilter: Texture.Linear }
            emissiveMap: door
            emissiveFactor: Qt.vector3d(0.16,0.24,0.29)
            roughness: 0.8; metalness: 0.26
        }
    }
    Panel { position: Qt.vector3d(0,0,-80); scale: Qt.vector3d(1.2,0.06,0.08) }
    Panel { position: Qt.vector3d(0,126,-76); scale: Qt.vector3d(0.56,0.12,0.18); materials: edge }
    Repeater3D {
        model: 5
        delegate: Panel {
            required property int index
            position: Qt.vector3d((index-2)*6,123,-66.8)
            scale: Qt.vector3d(0.045,0.012,0.006)
            materials: amber
        }
    }
    Repeater3D {
        model: 2
        delegate: Node {
            required property int index
            readonly property int side: index ? 1 : -1
            Panel { position: Qt.vector3d(side*84,80,0); scale: Qt.vector3d(0.06,1.66,1.8) }
            Node {
                position: Qt.vector3d(side*63, -3, -62)
                eulerRotation.y: -side*45
                Panel { position: Qt.vector3d(0,84,-3); scale: Qt.vector3d(0.64,1.68,0.06) }
                Panel { position: Qt.vector3d(0,4,3); scale: Qt.vector3d(0.64,0.08,0.06); materials: edge }
                Panel { position: Qt.vector3d(0,64,1); scale: Qt.vector3d(0.17,1.08,0.02); materials: edge }
                Panel { position: Qt.vector3d(-side*21,53,3); scale: Qt.vector3d(0.06,1.06,0.06); materials: edge }
                Panel { position: Qt.vector3d(-side*30,115,3); eulerRotation.z: side*45; scale: Qt.vector3d(0.06,0.29,0.06); materials: edge }
                Panel { position: Qt.vector3d(-side*30,115,6.1); eulerRotation.z: side*45; scale: Qt.vector3d(0.008,0.18,0.005); materials: amber }
                Repeater3D {
                    model: 4
                    delegate: Node {
                        required property int index
                        y: 25 + index*26
                        Panel { z: 2.4; scale: Qt.vector3d(0.17,0.258,0.012); materials: housing }
                        Panel { z: 3.1; scale: Qt.vector3d(0.033,0.196,0.009); materials: tube }
                    }
                }
            }
        }
    }
}
