package httpapi

// Comprueba la convención 7 (AGENTS.md): los dominios no se importan entre sí
// salvo platform, el núcleo compartido (identidad, permisos) y excepciones listadas.

import (
	"go/parser"
	"go/token"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const prefijoInterno = "medicitas/api/internal/"

// dominiosExcluidos no son dominios de negocio para esta regla.
var dominiosExcluidos = map[string]struct{}{
	"platform":    {},
	"httpapi":     {},
	"testsupport": {},
}

// nucleoCompartido: cualquier dominio puede importarlos; identidad también importa permisos.
var nucleoCompartido = map[string]struct{}{
	"identidad": {},
	"permisos":  {},
}

// excepcionArquitectura documenta un cruce origen→destino permitido hoy.
type excepcionArquitectura struct {
	origen, destino string
}

// clave une origen y destino para el mapa de uso de la allowlist.
func (e excepcionArquitectura) clave() string {
	return e.origen + "->" + e.destino
}

// excepcionesPermitidas: cada entrada debe usarse al menos una vez en código no _test.go
// o el test falla (la lista debe encogerse al refactorizar).
var excepcionesPermitidas = []excepcionArquitectura{
	// invalidación de caché (I7)
	{origen: "agenda", destino: "disponibilidad"},
	{origen: "catalogo", destino: "disponibilidad"},
	{origen: "citas", destino: "disponibilidad"},
	// bitácora RF18 en la misma transacción (I6)
	{origen: "notas", destino: "auditoria"},
	{origen: "pacientes", destino: "auditoria"},
}

func TestArquitectura_ModulosNoSeImportanEntreSi(t *testing.T) {
	permitidas := make(map[string]struct{}, len(excepcionesPermitidas))
	for _, e := range excepcionesPermitidas {
		permitidas[e.clave()] = struct{}{}
	}
	usadas := make(map[string]struct{})

	internalRoot, err := filepath.Abs("..")
	if err != nil {
		t.Fatal(err)
	}

	entries, err := os.ReadDir(internalRoot)
	if err != nil {
		t.Fatal(err)
	}

	fset := token.NewFileSet()

	for _, ent := range entries {
		if !ent.IsDir() {
			continue
		}
		origen := ent.Name()
		if _, ok := dominiosExcluidos[origen]; ok {
			continue
		}

		dominioDir := filepath.Join(internalRoot, origen)
		err := filepath.Walk(dominioDir, func(path string, info os.FileInfo, walkErr error) error {
			if walkErr != nil {
				return walkErr
			}
			if info.IsDir() {
				return nil
			}
			if !strings.HasSuffix(path, ".go") || strings.HasSuffix(path, "_test.go") {
				return nil
			}

			f, err := parser.ParseFile(fset, path, nil, parser.ImportsOnly)
			if err != nil {
				return err
			}

			rel, _ := filepath.Rel(internalRoot, path)
			for _, imp := range f.Imports {
				destino, cruce := dominioImportado(imp.Path.Value, origen)
				if destino == "" {
					continue
				}
				if !cruce {
					continue
				}

				clave := origen + "->" + destino
				if _, ok := permitidas[clave]; ok {
					usadas[clave] = struct{}{}
					continue
				}
				t.Errorf("import entre dominios no permitido: %s importa %s (archivo %s); agregar excepción documentada en arquitectura_test.go solo si es inevitable",
					origen, destino, filepath.ToSlash(rel))
			}
			return nil
		})
		if err != nil {
			t.Fatal(err)
		}
	}

	for _, e := range excepcionesPermitidas {
		clave := e.clave()
		if _, ok := usadas[clave]; !ok {
			t.Errorf("entrada allowlist sin uso (eliminar o refactorizar): %s -> %s", e.origen, e.destino)
		}
	}
}

// dominioImportado devuelve el primer segmento bajo internal/ y si es cruce entre dominios distintos.
func dominioImportado(pathLiteral, origen string) (destino string, cruce bool) {
	path := strings.Trim(pathLiteral, `"`)
	if !strings.HasPrefix(path, prefijoInterno) {
		return "", false
	}
	rest := strings.TrimPrefix(path, prefijoInterno)
	destino = strings.Split(rest, "/")[0]
	if destino == "platform" {
		return "", false
	}
	if _, ok := nucleoCompartido[destino]; ok {
		return "", false
	}
	if destino == origen {
		return "", false
	}
	return destino, true
}